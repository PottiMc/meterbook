"""Backups, integrity check at start-up, restore, and the access rules of the add-on."""

from __future__ import annotations

import os
import sqlite3
from contextlib import closing
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from meterbook import backup, security
from meterbook.main import create_app


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("METERBOOK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("METERBOOK_STATIC_DIR", str(tmp_path / "none"))
    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    monkeypatch.delenv("METERBOOK_ALLOWED_CLIENTS", raising=False)
    monkeypatch.setenv("METERBOOK_ALLOWED_HOSTS", "testserver")  # TestClient's host, see conftest.py
    return tmp_path


def _app(tmp_path: Path, **kwargs) -> TestClient:
    return TestClient(create_app(f"sqlite:///{tmp_path / 'meterbook.sqlite'}", run_scheduler=False), **kwargs)


def _property(client: TestClient, title: str = "House") -> int:
    r = client.post("/api/properties", json={"title": title})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _titles(client: TestClient) -> list[str]:
    return [p["title"] for p in client.get("/api/properties").json()]


# --- backups ----------------------------------------------------------------------------------------


def test_create_list_download_delete(env):
    client = _app(env)
    _property(client)
    r = client.post("/api/backups")
    assert r.status_code == 201
    name = r.json()["name"]
    assert r.json()["kind"] == "manual"
    listed = client.get("/api/backups").json()
    assert listed["available"] is True and [b["name"] for b in listed["backups"]] == [name]
    file = env / "backups" / name
    assert backup.check_file(file) is None
    # a single self-contained file: readable without -wal/-shm
    assert not file.with_name(name + "-wal").exists()
    with closing(sqlite3.connect(f"{file.as_uri()}?mode=ro", uri=True)) as conn:
        assert conn.execute("SELECT title FROM property").fetchall() == [("House",)]
    download = client.get(f"/api/backups/{name}/download")
    assert download.status_code == 200 and download.content.startswith(b"SQLite format 3\x00")
    assert client.delete(f"/api/backups/{name}").status_code == 204
    assert client.get("/api/backups").json()["backups"] == []


@pytest.mark.parametrize("name", ["../meterbook.sqlite", "meterbook.sqlite", "x.sqlite", "meterbook-1-daily.sqlite"])
def test_backup_names_are_checked(env, name):
    client = _app(env)
    assert client.get(f"/api/backups/{name}/download").status_code == 404
    assert client.post(f"/api/backups/{name}/restore").status_code in (404, 405)


def test_retention_keeps_the_newest(env):
    client = _app(env)
    engine = client.app.state.db.engine
    start = datetime(2026, 1, 1)
    for day in range(backup.KEEP["daily"] + 3):
        backup.create(engine, "daily", now=start + timedelta(days=day))
    daily = [b for b in backup.list_backups(client.app.state.db.file) if b.kind == "daily"]
    assert len(daily) == backup.KEEP["daily"]
    assert daily[0].created == start + timedelta(days=backup.KEEP["daily"] + 2)


def test_retention_within_one_second_keeps_the_newest(env):
    """Copies of the same second are numbered .2, .3, … .10: .10 is newer than .9, not older than .2."""
    client = _app(env)
    engine = client.app.state.db.engine
    now = datetime(2026, 1, 1, 12)
    created = [backup.create(engine, "manual", now=now) for _ in range(backup.KEEP["manual"] + 2)]
    manual = [b.name for b in backup.list_backups(client.app.state.db.file) if b.kind == "manual"]
    assert manual == [b.name for b in reversed(created)][: backup.KEEP["manual"]]


def test_restore_replaces_data_and_keeps_the_previous_state(env):
    client = _app(env)
    _property(client, "Before")
    name = client.post("/api/backups").json()["name"]
    _property(client, "After")
    assert sorted(_titles(client)) == ["After", "Before"]
    r = client.post(f"/api/backups/{name}/restore")
    assert r.status_code == 200, r.text
    assert _titles(client) == ["Before"]
    previous = r.json()["previous_state"]
    assert previous and previous.endswith("-restore.sqlite")
    # and back again
    assert client.post(f"/api/backups/{previous}/restore").status_code == 200
    assert sorted(_titles(client)) == ["After", "Before"]


def test_upload_and_restore_a_database(env, tmp_path_factory):
    other = tmp_path_factory.mktemp("other")
    source = TestClient(create_app(f"sqlite:///{other / 'meterbook.sqlite'}", run_scheduler=False))
    _property(source, "From elsewhere")
    source.app.state.db.engine.dispose()
    raw = (other / "meterbook.sqlite").read_bytes()  # a plain copy of a database in WAL mode

    client = _app(env)
    _property(client, "Here")
    r = client.post("/api/backups/upload", files={"file": ("old.sqlite", raw, "application/octet-stream")})
    assert r.status_code == 201, r.text
    assert r.json()["kind"] == "upload"
    assert client.post(f"/api/backups/{r.json()['name']}/restore").status_code == 200
    assert _titles(client) == ["From elsewhere"]


def test_upload_rejects_other_files(env):
    client = _app(env)
    r = client.post("/api/backups/upload", files={"file": ("x.sqlite", b"hello", "application/octet-stream")})
    assert r.status_code == 422 and r.json()["detail_code"] == "backup.upload_invalid"
    plain = env / "plain.sqlite"
    with closing(sqlite3.connect(plain)) as conn:
        conn.execute("CREATE TABLE something (x)")
        conn.commit()
    r = client.post("/api/backups/upload", files={"file": ("p.sqlite", plain.read_bytes(), "application/octet-stream")})
    assert r.status_code == 422 and "not a Meterbook database" in r.json()["detail"]
    assert client.get("/api/backups").json()["backups"] == []


@pytest.mark.parametrize("raw", [
    # nested deeper than the JSON parser recurses
    b'{"format": "meterbook-backup", "x": ' + b"[" * 100_000 + b"]" * 100_000 + b"}",
    # the main tables are no tables: the result would be an empty database offered for restore
    b'{"format": "meterbook-backup", "format_version": 1, "tables": {"property": 1, "meter": [], "reading": "x"}}',
])
def test_upload_rejects_broken_json_backups(env, raw):
    client = _app(env)
    r = client.post("/api/backups/upload", files={"file": ("b.json", raw, "application/json")})
    assert r.status_code == 422 and r.json()["detail_code"] == "backup.upload_invalid"
    assert client.get("/api/backups").json()["backups"] == []


def test_deleting_a_property_backs_up_first(env):
    client = _app(env)
    prop = _property(client)
    assert client.delete(f"/api/properties/{prop}").status_code == 204
    kinds = [b["kind"] for b in client.get("/api/backups").json()["backups"]]
    assert kinds == ["delete"]
    name = client.get("/api/backups").json()["backups"][0]["name"]
    with closing(sqlite3.connect(f"{(env / 'backups' / name).as_uri()}?mode=ro", uri=True)) as conn:
        assert conn.execute("SELECT count(*) FROM property").fetchone() == (1,)


def test_new_version_backs_up_before_migrating(env):
    client = _app(env)
    _property(client)
    db = client.app.state.db
    with db.engine.begin() as conn:
        conn.exec_driver_sql("UPDATE setting SET value = '0.0.1' WHERE key = 'app_version'")
    db.engine.dispose()
    again = _app(env)
    assert [b["kind"] for b in again.get("/api/backups").json()["backups"]] == ["update"]
    # the same version again: no further backup
    again.app.state.db.engine.dispose()
    third = _app(env)
    assert len(third.get("/api/backups").json()["backups"]) == 1


def test_fresh_database_needs_no_backup(env):
    client = _app(env)
    assert client.get("/api/backups").json()["backups"] == []


# --- integrity at start-up ---------------------------------------------------------------------------


def _damage(path: Path) -> None:
    data = bytearray(path.read_bytes())
    data[100:4096] = b"\xff" * (4096 - 100)  # first page: the schema
    path.write_bytes(bytes(data))


def test_damaged_database_is_replaced_by_the_newest_backup(env):
    client = _app(env)
    _property(client, "Saved")
    client.post("/api/backups")
    _property(client, "Lost")
    db = client.app.state.db
    with db.engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
    db.engine.dispose()
    _damage(env / "meterbook.sqlite")

    again = _app(env)
    assert _titles(again) == ["Saved"]
    status = again.get("/api/system/status").json()
    notice = status["integrity_notice"]
    assert notice["code"] == "restored" and notice["backup"].endswith("-manual.sqlite")
    assert (env / notice["damaged_file"]).exists()
    assert status["database_ok"] is True
    assert again.delete("/api/system/integrity-notice").status_code == 204
    assert again.get("/api/system/status").json()["integrity_notice"] is None


def test_damaged_database_without_backup_starts_empty(env):
    client = _app(env)
    _property(client)
    db = client.app.state.db
    with db.engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
    db.engine.dispose()
    _damage(env / "meterbook.sqlite")
    again = _app(env)
    assert _titles(again) == []
    notice = again.get("/api/system/status").json()["integrity_notice"]
    assert notice["code"] == "no_backup" and (env / notice["damaged_file"]).exists()


def test_snapshot_command(env):
    client = _app(env)
    _property(client)
    assert backup.main(["snapshot"]) == 0
    assert backup.main(["snapshot"]) == 0
    snapshots = [b for b in client.get("/api/backups").json()["backups"] if b["kind"] == "snapshot"]
    assert len(snapshots) == 1
    assert backup.main(["nonsense"]) == 2


def test_health_reports_database_errors(env, monkeypatch):
    client = _app(env)
    body = client.get("/api/health").json()
    assert body["status"] == "ok" and body["version"]
    monkeypatch.setattr(client.app.state.db, "healthy", lambda: False)
    assert client.get("/api/health").status_code == 503


# --- access rules ------------------------------------------------------------------------------------


def test_addon_answers_only_the_ingress_proxy(env, monkeypatch):
    monkeypatch.setenv("SUPERVISOR_TOKEN", "x")
    outsider = _app(env, client=("172.30.33.5", 50000))
    r = outsider.get("/api/properties")
    assert r.status_code == 403 and r.json()["detail_code"] == "security.client_denied"
    assert outsider.get("/api/health").status_code == 200  # watchdog
    ingress = _app(env, client=("172.30.32.2", 50000))
    assert ingress.get("/api/properties").status_code == 200
    assert _app(env, client=("127.0.0.1", 50000)).get("/api/properties").status_code == 200


def test_allowed_clients_can_be_configured(env, monkeypatch):
    monkeypatch.setenv("SUPERVISOR_TOKEN", "x")
    monkeypatch.setenv("METERBOOK_ALLOWED_CLIENTS", "192.168.1.0/24")
    assert _app(env, client=("192.168.1.20", 1)).get("/api/properties").status_code == 200
    assert _app(env, client=("172.30.32.2", 1)).get("/api/properties").status_code == 403
    monkeypatch.setenv("METERBOOK_ALLOWED_CLIENTS", "*")
    assert _app(env, client=("10.0.0.1", 1)).get("/api/properties").status_code == 200


def test_standalone_answers_any_client(env):
    assert _app(env, client=("10.0.0.1", 1)).get("/api/properties").status_code == 200


@pytest.mark.parametrize(
    ("host", "allowed"),
    [
        ("localhost", True),
        ("localhost:8099", True),
        ("meterbook.localhost:5173", True),
        ("127.0.0.1:8099", True),
        ("192.168.1.5", True),
        ("[::1]:8099", True),
        ("[fe80::1]", True),
        ("LOCALHOST.", True),
        # a name could be the attacker's, pointed at this machine (DNS rebinding)
        ("attacker.example", False),
        ("attacker.example:8099", False),
        ("homeassistant.local:8099", False),
        ("nas", False),
        ("localhost.attacker.example", False),
        ("127.0.0.1.nip.io", False),
        ("", False),
        ("[::1", False),
    ],
)
def test_standalone_answers_only_local_names_and_addresses(env, monkeypatch, host, allowed):
    monkeypatch.delenv("METERBOOK_ALLOWED_HOSTS")
    client = _app(env)
    r = client.get("/api/properties", headers={"host": host})
    assert r.status_code == (200 if allowed else 403)
    if not allowed:
        assert r.json()["detail_code"] == "security.host_denied"
        assert "METERBOOK_ALLOWED_HOSTS" in r.json()["detail"]
    # Docker's health check and the Supervisor's watchdog
    assert client.get("/api/health", headers={"host": host}).status_code == 200


def test_allowed_hosts_add_names(env, monkeypatch):
    monkeypatch.setenv("METERBOOK_ALLOWED_HOSTS", "Meterbook.Example.com, nas")
    client = _app(env)
    for host in ("meterbook.example.com", "meterbook.example.com:443", "nas:8099", "localhost:8099", "10.0.0.2"):
        assert client.get("/api/properties", headers={"host": host}).status_code == 200, host
    r = client.get("/api/properties", headers={"host": "attacker.example"})
    assert r.status_code == 403 and r.json()["detail_params"] == {"host": "attacker.example"}
    monkeypatch.setenv("METERBOOK_ALLOWED_HOSTS", "*")
    assert _app(env).get("/api/properties", headers={"host": "attacker.example"}).status_code == 200


def test_addon_accepts_the_host_name_ingress_passes_on(env, monkeypatch):
    # ingress forwards the browser's Host (the name Home Assistant is reached by) unchanged
    monkeypatch.setenv("SUPERVISOR_TOKEN", "x")
    monkeypatch.delenv("METERBOOK_ALLOWED_HOSTS")
    ingress = _app(env, client=("172.30.32.2", 50000))
    for host in ("homeassistant.local:8123", "my-home.duckdns.org", "192.168.1.5:8123"):
        assert ingress.get("/api/properties", headers={"host": host}).status_code == 200, host


@pytest.mark.parametrize(
    ("headers", "allowed"),
    [
        ({}, True),
        ({"sec-fetch-site": "same-origin"}, True),
        ({"sec-fetch-site": "none"}, True),
        ({"sec-fetch-site": "cross-site", "origin": "https://evil.example"}, False),
        # another app on the same host or a sibling subdomain (e.g. http://localhost:3000) is "same-site":
        # it may post forms (an uploaded backup, then its restore) just like a foreign site
        ({"sec-fetch-site": "same-site", "origin": "http://testserver:3000"}, False),
        ({"sec-fetch-site": "same-site"}, False),
        ({"origin": "https://evil.example"}, False),
        ({"origin": "null"}, False),
        ({"origin": "http://testserver"}, True),
        # behind ingress: Home Assistant's own address arrives as X-Forwarded-Host
        ({"origin": "https://ha.example:8123", "x-forwarded-host": "ha.example:8123"}, True),
    ],
)
def test_cross_site_writes_are_refused(env, headers, allowed):
    client = _app(env)
    r = client.post("/api/properties", json={"title": "X"}, headers=headers)
    if allowed:
        assert r.status_code == 201, r.text
    else:
        assert r.status_code == 403 and r.json()["detail_code"] == "security.cross_site"
    # reading is not affected
    assert client.get("/api/properties", headers=headers).status_code == 200


def test_security_headers(env):
    r = _app(env).get("/api/properties")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'self'" in r.headers["content-security-policy"]


def test_request_body_limit():
    app = FastAPI()
    app.post("/x")(lambda: {"ok": True})
    client = TestClient(security.AccessGuard(app, max_body=10))
    assert client.post("/x", content=b"12345").status_code == 200
    r = client.post("/x", content=b"x" * 11)
    assert r.status_code == 413 and r.json()["detail_code"] == "import.too_large"


def test_request_body_limit_without_content_length(env):
    """A body sent in chunks (no Content-Length) is counted while it is read."""
    client = TestClient(security.AccessGuard(create_app(f"sqlite:///{env / 'meterbook.sqlite'}", run_scheduler=False),
                                             max_body=100))

    def chunks(total: int):
        yield b'{"title": "'
        for _ in range(total // 10):
            yield b"x" * 10
        yield b'"}'

    r = client.post("/api/properties", content=chunks(1000), headers={"content-type": "application/json"})
    assert r.status_code == 413 and r.json()["detail_code"] == "import.too_large"
    r = client.post("/api/properties", content=chunks(20), headers={"content-type": "application/json"})
    assert r.status_code == 201, r.text
    head = b'--b\r\nContent-Disposition: form-data; name="file"; filename="x.sqlite"\r\n\r\n'
    r = client.post("/api/backups/upload", content=iter([head, b"x" * 500, b"\r\n--b--\r\n"]),
                    headers={"content-type": "multipart/form-data; boundary=b"})
    assert r.status_code == 413 and r.json()["detail_code"] == "import.too_large"


def test_upload_limit(env, monkeypatch):
    import meterbook.api as api_module

    monkeypatch.setattr(api_module, "MAX_IMPORT_BYTES", 1000)
    r = _app(env).post("/api/import/ehwplus/preview", files={"file": ("x.json", b"{" + b" " * 2000 + b"}", "application/json")})
    assert r.status_code == 413 and r.json()["detail_params"]["max_mb"] == 0


def test_stale_previews_are_removed(tmp_path):
    token = "a" * 32
    old = [tmp_path / f"{token}.json", tmp_path / f"{token}.name"]
    archive = tmp_path / f"{'b' * 32}.imported.json"
    fresh = tmp_path / f"{'c' * 32}.csv"
    for p in [*old, archive, fresh]:
        p.write_text("x")
    past = time.time() - 2 * 24 * 3600
    for p in [*old, archive]:
        os.utime(p, (past, past))
    assert security.remove_stale_previews(tmp_path) == 2
    assert archive.exists() and fresh.exists() and not any(p.exists() for p in old)


# --- Home Assistant token ---------------------------------------------------------------------------


def test_token_is_never_sent_to_a_new_address(env):
    client = _app(env)
    assert client.put("/api/ha/settings", json={"url": "http://ha.local:8123", "token": "secret"}).status_code == 200
    # the frontend sends the unchanged address along with other settings
    assert client.put("/api/ha/settings", json={"url": "http://ha.local:8123/", "pull_enabled": False}).status_code == 200
    r = client.put("/api/ha/settings", json={"url": "http://attacker.example"})
    assert r.status_code == 422 and r.json()["detail_code"] == "ha.token_required_for_new_url"
    assert client.get("/api/ha/settings").json()["url"] == "http://ha.local:8123"
    r = client.put("/api/ha/settings", json={"url": "http://new.local:8123", "token": "other"})
    assert r.status_code == 200 and r.json()["has_token"] is True
    # an empty address drops the token as well
    r = client.put("/api/ha/settings", json={"url": ""})
    assert r.status_code == 200 and r.json()["has_token"] is False


def test_token_of_an_own_instance_is_never_sent_to_a_new_address(env):
    client = _app(env)
    prop = _property(client)
    url = f"/api/ha/properties/{prop}/connection"
    assert client.put(url, json={"mode": "own", "url": "http://second.local", "token": "secret"}).status_code == 200
    assert client.put(url, json={"mode": "own", "url": "http://second.local"}).status_code == 200
    r = client.put(url, json={"mode": "own", "url": "http://attacker.example"})
    assert r.status_code == 422 and r.json()["detail_code"] == "ha.token_required_for_new_url"
    assert client.get(url).json()["has_token"] is True
