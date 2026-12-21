"""Stage 5: reading reminders (interval, fixed days, calendar file, Home Assistant), JSON backup,
long-term statistics for Home Assistant."""

import json
import logging
from datetime import date, datetime, timedelta
from urllib.parse import unquote
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient

from meterbook.domain import reminder_dates
from meterbook.ha import client as ha_client
from meterbook.ha import scheduler, settings, statistics_import
from meterbook.main import create_app

from test_home_assistant import FakeHA

BERLIN = ZoneInfo("Europe/Berlin")


class FakeHAWithServices(FakeHA):
    def __init__(self):
        super().__init__()
        self.calls: list[tuple[str, dict]] = []
        self.ws: list[dict] = []
        self.fail_service: set[str] = set()

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = unquote(request.url.path)
        if request.headers.get("Authorization") == f"Bearer {self.token}" and path.startswith("/api/services"):
            if request.method == "GET":
                return httpx.Response(200, json=[
                    {"domain": "notify", "services": {"mobile_app_phone": {}, "send_message": {}, "family": {}}},
                    {"domain": "light", "services": {"turn_on": {}}},
                ])
            service = path.removeprefix("/api/services/").replace("/", ".")
            if service in self.fail_service:
                return httpx.Response(400)
            self.calls.append((service, json.loads(request.content)))
            return httpx.Response(200, json=[])
        return super().handler(request)


@pytest.fixture
def ha(monkeypatch):
    fake = FakeHAWithServices()
    monkeypatch.setattr(ha_client, "DEFAULT_TRANSPORT", httpx.MockTransport(fake.handler))
    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)

    def ws_commands(self, commands, timeout=60):
        fake.ws.extend(commands)
        return [{"id": i, "type": "result", "success": True, "result": None} for i, _ in enumerate(commands, 1)]

    monkeypatch.setattr(ha_client.HAClient, "ws_commands", ws_commands)
    return fake


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("METERBOOK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("METERBOOK_STATIC_DIR", str(tmp_path / "none"))
    return TestClient(create_app(f"sqlite:///{tmp_path / 'meterbook.sqlite'}", run_scheduler=False))


def _property(client, title="Haus"):
    return client.post("/api/properties", json={"title": title}).json()["id"]


def _meter(client, prop, **extra):
    body = {"kind": "electricity", "name": "Strom", "unit": "kWh"} | extra
    r = client.post(f"/api/properties/{prop}/meters", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _connect(client, ha):
    client.put("/api/ha/settings", json={"url": "http://ha.local:8123", "token": ha.token})


# --- fixed reading days -----------------------------------------------------------------------------


def test_reminder_dates_are_checked_and_sorted():
    assert reminder_dates.normalize(["12-31", "3-1", "12-31"]) == ["03-01", "12-31"]
    assert reminder_dates.normalize("06-30,01-15") == ["01-15", "06-30"]
    assert reminder_dates.to_db([]) is None
    for bad in ("13-01", "02-30", "31.12.", "x"):
        with pytest.raises(ValueError):
            reminder_dates.normalize([bad])
    with pytest.raises(ValueError):
        reminder_dates.normalize([f"01-{d:02d}" for d in range(1, 14)])
    # 02-29 outside a leap year falls on 02-28
    assert reminder_dates.on_year("02-29", 2027) == date(2027, 2, 28)


def test_fixed_day_is_due_until_read_on_or_shortly_before_it():
    today = date(2027, 1, 5)
    assert reminder_dates.due_since(["12-31"], datetime(2026, 12, 1), today) == date(2026, 12, 31)
    # read three days before the fixed day: covered
    assert reminder_dates.due_since(["12-31"], datetime(2026, 12, 28, 18), today) is None
    # long past: no longer reminded
    assert reminder_dates.due_since(["10-01"], datetime(2026, 1, 1), today) is None
    assert reminder_dates.next_due(["12-31", "06-30"], datetime(2026, 12, 31), today) == date(2027, 6, 30)


def test_meter_api_stores_reading_days(client):
    prop = _property(client)
    meter = _meter(client, prop, reading_reminder_dates=["12-31", "6-30"])
    assert meter["reading_reminder_dates"] == ["06-30", "12-31"]
    r = client.patch(f"/api/meters/{meter['id']}", json={"reading_reminder_dates": ["01-15"]})
    assert r.json()["reading_reminder_dates"] == ["01-15"]
    assert client.patch(f"/api/meters/{meter['id']}", json={"reading_reminder_dates": ["02-30"]}).status_code == 422
    r = client.patch(f"/api/meters/{meter['id']}", json={"reading_reminder_dates": []})
    assert r.json()["reading_reminder_dates"] == []


# --- reading plan and calendar ----------------------------------------------------------------------


def test_reading_plan_and_calendar(client):
    prop = _property(client)
    water = _meter(client, prop, kind="water_cold", name="Wasser, Keller", unit="m³", reading_reminder_days=30,
                   reading_reminder_dates=["12-31"])
    power = _meter(client, prop, reading_reminder_days=0)
    _meter(client, prop, name="Auto", ha_entity_id="sensor.strom")
    client.post(f"/api/meters/{water['id']}/readings", json={"at": "2026-10-01T10:00:00", "value": 100})
    client.post(f"/api/meters/{power['id']}/readings", json={"at": "2026-11-20T10:00:00", "value": 5})

    plan = client.get(f"/api/properties/{prop}/reading-plan", params={"today": "2026-11-15"}).json()
    by_name = {m["name"]: m for m in plan["meters"]}
    assert by_name["Wasser, Keller"]["due_since"] == "2026-10-31" and by_name["Wasser, Keller"]["reason"] == "interval"
    assert by_name["Strom"]["due_since"] is None and by_name["Strom"]["next_due"] is None
    assert by_name["Auto"]["automatic"] and by_name["Auto"]["reason"] == "never"
    assert plan["default_days"] == 30 and plan["reminder_enabled"] is False

    r = client.get(f"/api/properties/{prop}/reading-plan.ics", params={"lang": "de"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar")
    text = r.text
    assert text.startswith("BEGIN:VCALENDAR\r\n") and text.endswith("END:VCALENDAR\r\n")
    assert "SUMMARY:Zähler ablesen: Wasser\\, Keller" in text
    assert "RRULE:FREQ=DAILY;INTERVAL=30" in text and "RRULE:FREQ=YEARLY" in text
    assert "TRIGGER:PT18H0M" in text
    assert "Auto" not in text and "ablesen: Strom" not in text  # automatic meter, meter without reminder
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))


# --- reminder through Home Assistant ----------------------------------------------------------------


def test_reminder_settings(client, ha):
    out = client.put("/api/ha/settings", json={
        "reminder_enabled": True, "reminder_days": 14, "reminder_time": "07:30", "reminder_repeat_days": 0,
        "reminder_target": "notify.mobile_app_phone", "reminder_link": "/hassio/ingress/x_meterbook"}).json()
    assert out["reminder_enabled"] and out["reminder_days"] == 14 and out["reminder_time"] == "07:30"
    assert out["reminder_repeat_days"] == 0 and out["reminder_target"] == "notify.mobile_app_phone"
    assert client.put("/api/ha/settings", json={"reminder_target": "notify mobile"}).status_code == 422
    # only notify services: the setting must not call any other service of Home Assistant
    for other in ("lock.unlock", "script.open_garage", "homeassistant.restart", "notify.x.y", "notify."):
        r = client.put("/api/ha/settings", json={"reminder_target": other})
        assert r.status_code == 422 and r.json()["detail_code"] == "ha.reminder_target_invalid", other
    assert client.get("/api/ha/settings").json()["reminder_target"] == "notify.mobile_app_phone"
    out = client.put("/api/ha/settings", json={"reminder_target": "mobile_app_phone"}).json()
    assert out["reminder_target"] == "mobile_app_phone"  # short for notify.mobile_app_phone
    assert client.put("/api/ha/settings", json={"reminder_target": ""}).json()["reminder_target"] == ""
    assert client.put("/api/ha/settings", json={"reminder_link": "javascript:alert(1)"}).status_code == 422
    assert client.put("/api/ha/settings", json={"reminder_time": "7 Uhr"}).status_code == 422


def test_notify_targets_list_phones_first(client, ha):
    _connect(client, ha)
    targets = client.get("/api/ha/notify-targets").json()
    assert [t["target"] for t in targets] == ["notify.mobile_app_phone", "notify.family"]
    assert targets[0]["mobile_app"] and not targets[1]["mobile_app"]


def test_scheduler_sends_reminder_once_and_withdraws_it(client, ha):
    prop = _property(client)
    meter = _meter(client, prop)
    client.post(f"/api/meters/{meter['id']}/readings", json={"at": "2026-10-01T10:00:00", "value": 1})
    _connect(client, ha)
    client.put("/api/ha/settings", json={"reminder_enabled": True, "reminder_target": "notify.mobile_app_phone",
                                         "pull_enabled": False})
    db = client.app.state.db

    before = datetime(2026, 11, 15, 12, 0, tzinfo=BERLIN)
    assert scheduler.run_once(db, now=before)["reminded"] == []  # before the reminder time
    summary = scheduler.run_once(db, now=before.replace(hour=18, minute=5))
    assert [r["meter_ids"] for r in summary["reminded"]] == [[meter["id"]]]
    service, data = ha.calls[-1]
    assert service == "notify.mobile_app_phone" and "Strom" in data["message"]
    assert data["data"]["tag"] == f"meterbook_reminder_{prop}"
    # not again the same day
    assert scheduler.run_once(db, now=before.replace(hour=19))["reminded"] == []

    # read: the notification is withdrawn
    client.post(f"/api/meters/{meter['id']}/readings", json={"at": "2026-11-16T09:00:00", "value": 2})
    scheduler.run_once(db, now=datetime(2026, 11, 16, 10, 0, tzinfo=BERLIN))
    assert ha.calls[-1] == ("notify.mobile_app_phone",
                            {"message": "clear_notification", "data": {"tag": f"meterbook_reminder_{prop}"}})


def test_a_failing_reminder_does_not_stop_the_scheduler(client, ha, monkeypatch):
    prop = _property(client)
    _meter(client, prop)
    _connect(client, ha)
    client.put("/api/ha/settings", json={"reminder_enabled": True, "pull_enabled": False})

    def broken(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(scheduler.reminders, "run", broken)
    summary = scheduler.run_once(client.app.state.db, now=datetime(2026, 11, 15, 18, 5, tzinfo=BERLIN))
    assert summary["errors"] == ["reading reminder: boom"]


def test_stored_reading_days_are_read_tolerantly(client):
    prop = _property(client)
    meter = _meter(client, prop)
    with client.app.state.db.sessionmaker() as session:
        from meterbook import models

        session.get(models.Meter, meter["id"]).reading_reminder_dates = "13-45,12-31"
        session.commit()
    assert client.get(f"/api/properties/{prop}/meters").json()[0]["reading_reminder_dates"] == []
    # input through the API stays strict
    r = client.patch(f"/api/meters/{meter['id']}", json={"reading_reminder_dates": ["13-45"]})
    assert r.status_code == 422


def test_reminder_falls_back_to_a_home_assistant_notification(client, ha):
    prop = _property(client)
    meter = _meter(client, prop, reading_reminder_dates=["11-10"])
    client.post(f"/api/meters/{meter['id']}/readings", json={"at": "2026-11-01T10:00:00", "value": 1})
    _connect(client, ha)
    client.put("/api/ha/settings", json={"reminder_enabled": True, "reminder_days": 0, "pull_enabled": False,
                                         "reminder_target": "notify.family"})
    ha.fail_service.add("notify.family")
    summary = scheduler.run_once(client.app.state.db, now=datetime(2026, 11, 12, 18, 30, tzinfo=BERLIN))
    assert summary["reminded"][0]["channel"] == "persistent"
    service, data = ha.calls[-1]
    assert service == "persistent_notification.create" and "Stichtag 10.11.2026" in data["message"]


def test_stored_target_of_another_domain_is_not_called(client, ha, caplog):
    prop = _property(client)
    meter = _meter(client, prop, reading_reminder_dates=["11-10"])
    client.post(f"/api/meters/{meter['id']}/readings", json={"at": "2026-11-01T10:00:00", "value": 1})
    _connect(client, ha)
    client.put("/api/ha/settings", json={"reminder_enabled": True, "reminder_days": 0, "pull_enabled": False})
    db = client.app.state.db
    with db.sessionmaker() as session:  # stored before only notify services were accepted
        settings.put(session, "reminder_target", "lock.unlock")
        session.commit()
    with caplog.at_level(logging.WARNING, logger="meterbook.ha"):
        summary = scheduler.run_once(db, now=datetime(2026, 11, 12, 18, 30, tzinfo=BERLIN))
    assert summary["reminded"][0]["channel"] == "persistent"
    assert [service for service, _ in ha.calls if not service.startswith("persistent_notification.")] == []
    assert "lock.unlock" in caplog.text
    out = client.post("/api/ha/reminder/test", params={"property_id": prop}).json()
    assert out["channel"] == "persistent"
    assert all(service.startswith("persistent_notification.") for service, _ in ha.calls)


def test_reminder_test_endpoint(client, ha):
    prop = _property(client)
    _meter(client, prop)
    _connect(client, ha)
    out = client.post("/api/ha/reminder/test", params={"property_id": prop}).json()
    assert out["delivered"] and out["channel"] == "persistent" and len(out["due_meter_ids"]) == 1
    assert ha.calls[-1][1]["notification_id"] == f"meterbook_test_{prop}"


# --- JSON backup ------------------------------------------------------------------------------------


def test_json_backup_round_trip(client, ha):
    prop = _property(client, "Vorher")
    meter = _meter(client, prop, reading_reminder_dates=["12-31"])
    for day, value in ((1, 10.0), (11, 20.5)):
        client.post(f"/api/meters/{meter['id']}/readings", json={"at": f"2026-11-{day:02d}T20:00:00", "value": value})
    client.put(f"/api/ha/properties/{prop}/connection", json={"mode": "own", "url": "http://other:8123", "token": "geheim"})
    _connect(client, ha)

    r = client.get("/api/backups/export.json")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert "geheim" not in r.text and ha.token not in r.text
    data = r.json()
    assert data["format"] == "meterbook-backup" and len(data["tables"]["reading"]["rows"]) == 2

    _property(client, "Nachher")
    r = client.post("/api/backups/upload", files={"file": ("b.json", r.content, "application/json")})
    assert r.status_code == 201, r.text
    assert client.post(f"/api/backups/{r.json()['name']}/restore").status_code == 200
    assert [p["title"] for p in client.get("/api/properties").json()] == ["Vorher"]
    restored = client.get(f"/api/meters/{meter['id']}").json()
    assert restored["reading_reminder_dates"] == ["12-31"] and restored["last_value"] == 20.5
    readings = client.get(f"/api/meters/{meter['id']}/readings").json()
    assert sorted(x["at"] for x in readings) == ["2026-11-01T20:00:00", "2026-11-11T20:00:00"]
    assert client.get(f"/api/ha/properties/{prop}/connection").json()["has_token"] is False


def test_json_backup_from_an_older_version_and_broken_files(client):
    prop = _property(client)
    _meter(client, prop)
    data = client.get("/api/backups/export.json").json()
    # an older version without this column: the default is used
    meter = data["tables"]["meter"]
    i = meter["columns"].index("costs_enabled")
    meter["columns"].pop(i)
    for row in meter["rows"]:
        row.pop(i)
    data["tables"]["unknown_future_table"] = {"columns": ["x"], "rows": [[1]]}
    r = client.post("/api/backups/upload", files={"file": ("b.json", json.dumps(data).encode(), "application/json")})
    assert r.status_code == 201, r.text
    assert client.post(f"/api/backups/{r.json()['name']}/restore").status_code == 200
    assert client.get(f"/api/properties/{prop}/meters").json()[0]["costs_enabled"] is True

    # saved by an editor with a byte order mark
    r = client.post("/api/backups/upload", files={"file": ("b.json", b"\xef\xbb\xbf" + json.dumps(data).encode(),
                                                           "application/json")})
    assert r.status_code == 201, r.text

    for raw in (b"{not json", json.dumps({"format": "other"}).encode(),
                json.dumps(data | {"format_version": 99}).encode()):
        r = client.post("/api/backups/upload", files={"file": ("b.json", raw, "application/json")})
        assert r.status_code == 422 and r.json()["detail_code"] == "backup.upload_invalid"
    broken = json.loads(json.dumps(data))
    broken["tables"]["reading"] = {"columns": ["id", "meter_id", "at", "value"], "rows": [[1, 999, "2026-01-01T00:00:00", 1]]}
    r = client.post("/api/backups/upload", files={"file": ("b.json", json.dumps(broken).encode(), "application/json")})
    assert r.status_code == 422


# --- long-term statistics ---------------------------------------------------------------------------


def _with_contract(client, prop):
    client.post(f"/api/properties/{prop}/contracts", json={
        "kind": "electricity", "name": "Tarif", "start": "2026-01-01", "unit_price_ct": 30.0,
        "base_price": 120.0, "base_price_months": 12})


def test_statistics_import_writes_daily_totals(client, ha):
    prop = _property(client)
    meter = _meter(client, prop)
    _with_contract(client, prop)
    for day, value in ((1, 100.0), (11, 120.0)):
        client.post(f"/api/meters/{meter['id']}/readings", json={"at": f"2026-11-{day:02d}T00:00:00", "value": value})
    _connect(client, ha)
    out = client.post("/api/ha/statistics/import").json()
    assert out["errors"] == []
    consumption = statistics_import.statistic_id(meter["id"], "consumption")
    costs = statistics_import.statistic_id(meter["id"], "costs")
    assert out["statistics"] == sorted([consumption, costs])

    sent = {c["metadata"]["statistic_id"]: c for c in ha.ws}
    meta = sent[consumption]["metadata"]
    assert meta == {"source": "meterbook", "statistic_id": consumption, "name": "Strom (Meterbook)",
                    "unit_of_measurement": "kWh", "has_sum": True, "mean_type": 0, "unit_class": "energy"}
    rows = sent[consumption]["stats"]
    assert rows[0]["start"] == "2026-11-01T00:00:00+01:00" and len(rows) == 10
    assert rows[-1]["sum"] == pytest.approx(20.0)
    assert all(b["sum"] >= a["sum"] for a, b in zip(rows, rows[1:]))
    cost_rows = sent[costs]["stats"]
    assert sent[costs]["metadata"]["unit_of_measurement"] == "EUR"
    # 20 kWh × 0.30 € + 10 days of 120 €/year
    assert cost_rows[-1]["sum"] == pytest.approx(6.0 + 10 * 120 / 365, abs=0.01)


def test_statistics_import_falls_back_to_the_older_format(client, ha, monkeypatch):
    prop = _property(client)
    meter = _meter(client, prop, costs_enabled=False)
    for day, value in ((1, 1.0), (3, 2.0)):
        client.post(f"/api/meters/{meter['id']}/readings", json={"at": f"2026-11-{day:02d}T00:00:00", "value": value})
    _connect(client, ha)
    sent = []

    def old_ha(self, commands, timeout=60):
        sent.append(commands)
        if "mean_type" in commands[0]["metadata"]:
            return [{"success": False, "error": {"message": "extra keys not allowed @ data['metadata']['mean_type']"}}
                    for _ in commands]
        return [{"success": True} for _ in commands]

    monkeypatch.setattr(ha_client.HAClient, "ws_commands", old_ha)
    out = client.post("/api/ha/statistics/import").json()
    assert out["errors"] == [] and len(sent) == 2
    assert sent[1][0]["metadata"]["has_mean"] is False and "mean_type" not in sent[1][0]["metadata"]


def test_statistics_import_runs_once_a_day_after_the_pull_time(client, ha):
    prop = _property(client)
    meter = _meter(client, prop)
    client.post(f"/api/meters/{meter['id']}/readings", json={"at": "2026-11-01T00:00:00", "value": 1})
    client.post(f"/api/meters/{meter['id']}/readings", json={"at": "2026-11-02T00:00:00", "value": 2})
    _connect(client, ha)
    client.put("/api/ha/settings", json={"statistics_enabled": True, "pull_enabled": False})
    db = client.app.state.db
    day = datetime(2026, 11, 15, 19, 0, tzinfo=BERLIN)
    assert scheduler.run_once(db, now=day)["statistics"] == 0
    assert scheduler.run_once(db, now=day.replace(hour=20, minute=5))["statistics"] == 1
    assert scheduler.run_once(db, now=day.replace(hour=21))["statistics"] == 0
    assert scheduler.run_once(db, now=day + timedelta(days=1, hours=2))["statistics"] == 1
