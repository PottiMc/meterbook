"""Scenario tests (regressions) for import, Home Assistant, onboarding and the API layer."""

import json
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient

from meterbook.ha import client as ha_client
from meterbook.ha import scheduler, sync
from meterbook.importers import csv_import, ehwplus
from meterbook.main import create_app

from test_home_assistant import FakeHA, at, setup_water

SAMPLE = Path(__file__).parent / "fixtures" / "ehwplus_sample.json"
BERLIN = ZoneInfo("Europe/Berlin")


@pytest.fixture
def ha(monkeypatch):
    fake = FakeHA()
    monkeypatch.setattr(ha_client, "DEFAULT_TRANSPORT", httpx.MockTransport(fake.handler))
    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    return fake


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("METERBOOK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("METERBOOK_STATIC_DIR", str(tmp_path / "none"))
    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    return TestClient(create_app(f"sqlite:///{tmp_path / 't.sqlite'}", run_scheduler=False))


def _property(client, title="Haus") -> int:
    return client.post("/api/properties", json={"title": title}).json()["id"]


def _meter(client, prop, **kw) -> int:
    body = {"kind": "electricity", "name": "Strom", "unit": "kWh"} | kw
    return client.post(f"/api/properties/{prop}/meters", json=body).json()["id"]


def _csv_preview(client, prop, raw: bytes, meter_id=None):
    data = {"property_id": prop} | ({"meter_id": meter_id} if meter_id else {})
    return client.post("/api/import/csv/preview", data=data, files={"file": ("d.csv", raw, "text/csv")})


# --- CSV ----------------------------------------------------------------------------------------


def test_csv_nan_and_infinity_are_no_numbers():
    for text in ("nan", "NaN", "inf", "-Infinity", "1e400", "1_000"):
        with pytest.raises(ValueError):
            csv_import.parse_number(text)
    raw = b"zaehler;art;zeitpunkt;stand\nStrom;Strom;01.01.2026;nan\nStrom;Strom;02.01.2026;12\n"
    result = csv_import.parse(raw)
    assert [r.value for r in result.meters[0].readings] == [12]
    assert [e.code for e in result.errors] == ["csv.bad_number"]


def test_csv_thousands_separators_only():
    assert csv_import.parse_number("12.345.678") == 12345678
    assert csv_import.parse_number("1,234,567") == 1234567
    assert csv_import.parse_number("1.234,5") == 1234.5
    assert csv_import.parse_number("1 234,5") == 1234.5
    assert csv_import.parse_number("345.25") == 345.25  # one dot stays a decimal point


def test_csv_old_mac_line_ends_do_not_crash(client):
    raw = b"zaehler;art;zeitpunkt;stand\rStrom;Strom;01.01.2026;5\rStrom;Strom;02.01.2026;6\r"
    result = csv_import.parse(raw)
    assert result.errors == [] and len(result.meters[0].readings) == 2
    assert _csv_preview(client, _property(client), raw).status_code == 200


def test_csv_utf16_excel_unicode_text():
    raw = "zaehler\tart\tzeitpunkt\tstand\nStromzähler\tStrom\t01.01.2026\t1.234,5\n".encode("utf-16")
    result = csv_import.parse(raw)
    assert result.errors == [] and result.meters[0].name == "Stromzähler"
    assert result.meters[0].readings[0].value == 1234.5


def test_csv_two_digit_year_is_not_in_the_next_century():
    assert csv_import.parse_time("31.12.99") == datetime(1999, 12, 31)
    assert csv_import.parse_time("01.02.26 08:30") == datetime(2026, 2, 1, 8, 30)
    with pytest.raises(ValueError):
        csv_import.parse_time("01.01.202")  # typo, not the year 202


def test_csv_error_lines_count_blank_lines():
    raw = b"zaehler;art;zeitpunkt;stand\n\nStrom;Strom;01.01.2026;5\n\nStrom;Strom;gestern;6\n"
    result = csv_import.parse(raw)
    assert [e.params["line"] for e in result.errors] == [5]


def test_csv_decimal_comma_in_comma_separated_file_is_an_error():
    raw = b"zaehler,art,zeitpunkt,stand\nStrom,Strom,2026-01-01,1234,5\nStrom,Strom,2026-02-01,\"1300,5\"\n"
    result = csv_import.parse(raw)
    assert [e.code for e in result.errors] == ["csv.extra_columns"]
    assert [r.value for r in result.meters[0].readings] == [1300.5]  # not 1234
    # trailing empty columns (Excel) are fine
    assert csv_import.parse(b"zaehler;art;zeitpunkt;stand\nStrom;Strom;01.01.2026;5;;\n").errors == []


def test_csv_repeated_rows_are_imported_once(client):
    prop = _property(client)
    raw = ("zaehler;art;zeitpunkt;stand\n" + "Strom;Strom;01.01.2026;10\n" * 3 + "Strom;Strom;01.02.2026;20\n").encode()
    pre = _csv_preview(client, prop, raw).json()
    assert pre["meters"][0]["new_readings"] == 2 and pre["meters"][0]["duplicates"] == 2
    done = client.post("/api/import/csv/commit", json={"token": pre["token"], "property_id": prop}).json()
    assert done["readings"] == 2 and done["skipped"] == 2
    # submitting the same preview twice is refused and adds nothing
    again = client.post("/api/import/csv/commit", json={"token": pre["token"], "property_id": prop})
    assert again.status_code == 409 and again.json()["detail_code"] == "import.already_committed"
    meter = client.get(f"/api/properties/{prop}/meters").json()[0]
    assert len(client.get(f"/api/meters/{meter['id']}/readings").json()) == 2


def test_csv_chosen_target_does_not_swallow_several_meters(client):
    prop = _property(client)
    target = _meter(client, prop)
    pre = _csv_preview(client, prop, csv_import.template_csv(), meter_id=target).json()
    assert {m["action"] for m in pre["meters"]} == {"error"}
    assert pre["meters"][0]["problem_code"] == "csv.target_several_meters"
    assert client.post("/api/import/csv/commit", json={"token": pre["token"], "property_id": prop,
                                                       "meter_id": target}).status_code == 422
    assert client.get(f"/api/meters/{target}/readings").json() == []
    # a two-column file still goes into the chosen meter
    pre = _csv_preview(client, prop, b"01.01.2026;5\n02.01.2026;6\n", meter_id=target).json()
    assert pre["meters"][0]["action"] == "add" and pre["meters"][0]["new_readings"] == 2


def test_csv_large_reimport_is_fast(client):
    import time as clock

    prop = _property(client)
    start = datetime(2020, 1, 1)
    lines = ["zaehler;art;zeitpunkt;stand"] + [
        f"Strom;Strom;{(start + timedelta(hours=i)).isoformat()};{i * 0.5:.1f}" for i in range(20_000)]
    raw = "\n".join(lines).encode()
    pre = _csv_preview(client, prop, raw).json()
    client.post("/api/import/csv/commit", json={"token": pre["token"], "property_id": prop})
    begin = clock.perf_counter()
    again = _csv_preview(client, prop, raw).json()
    assert again["meters"][0]["duplicates"] == 20_000 and again["meters"][0]["new_readings"] == 0
    assert clock.perf_counter() - begin < 20  # was quadratic: 20 000 × 20 000 comparisons


# --- EHW+ ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("payload", [
    {"counters": {"a": 1}},
    {"counters": ["x"]},
    {"counters": [{"counterType": "ELECTRICITY", "entries": {"entries": []}}]},  # no uuid
    {"counters": [{"uuid": "a", "counterType": "ELECTRICITY", "entries": {"entries": [{"date": 12345, "value": 1}]}}]},
    {"counters": [], "rooms": ["Küche"]},
    {"counters": [], "address": "Hauptstraße 1"},
])
def test_ehw_damaged_file_is_rejected_not_a_server_error(client, payload):
    r = client.post("/api/import/ehwplus/preview",
                    files={"file": ("x.json", json.dumps(payload).encode(), "application/json")})
    assert r.status_code == 422 and "could not be read" in r.json()["detail"]
    assert r.json()["detail_code"] == "import.unreadable"


def test_ehw_dates_with_offset_mixed_with_local_dates():
    result = ehwplus.parse(json.dumps({"counters": [{"uuid": "a", "counterType": "ELECTRICITY", "entries": {"entries": [
        {"date": "2026-01-02T10:00:00", "value": 2}, {"date": "2026-01-01T10:00:00Z", "value": 1}]}}]}))
    assert [(r.at, r.value) for r in result.meters[0].readings] == [
        (datetime(2026, 1, 1, 10), 1), (datetime(2026, 1, 2, 10), 2)]


def test_ehw_newer_export_only_adds_what_is_new(client):
    data = json.loads(SAMPLE.read_text(encoding="utf-8"))

    def upload(payload):
        pre = client.post("/api/import/ehwplus/preview",
                          files={"file": ("e.json", json.dumps(payload).encode(), "application/json")}).json()
        return pre, client.post("/api/import/ehwplus/commit", json={"token": pre["token"]}).json()

    _, first = upload(data)
    prop = first["property_id"]
    counts = {m["name"]: m["reading_count"] for m in client.get(f"/api/properties/{prop}/meters").json()}
    data["counters"][1]["entries"]["entries"].append({"date": "2024-12-01T00:00:00.000", "value": 5000.0})
    data["counters"].append({"uuid": "new-m", "counterType": "WATER_WARM", "counterName": "Warmwässer",
                             "counterUnit": "m3", "entries": {"entries": [{"date": "2024-06-01T00:00:00", "value": 1500}]}})
    pre, second = upload(data)
    assert pre["merge"] == {"new_meters": 1, "new_readings": 2, "new_contracts": 0}
    assert second["mode"] == "merge" and second["property_id"] == prop
    meters = {m["name"]: m for m in client.get(f"/api/properties/{prop}/meters").json()}
    assert meters["Warmwässer"]["last_value"] == pytest.approx(1.5)  # litres → m³
    assert sum(m["reading_count"] for m in meters.values()) == sum(counts.values()) + 2
    _, third = upload(data)
    assert third["readings"] == 0 and third["meters"] == 0


# --- Home Assistant -----------------------------------------------------------------------------


def test_ha_nan_state_is_no_value(client, ha):
    prop, meter = setup_water(client, ha, [(at(21, 19), "nan")])
    result = client.post("/api/ha/pull", json={"day": "2026-11-21"}).json()[0]
    assert result["status"] == "error" and result["message_code"] == "not_a_number"
    assert len(client.get(f"/api/meters/{meter}/readings").json()) == 4


def test_ha_wh_sensor_into_kwh_meter(client, ha):
    prop = _property(client)
    meter = _meter(client, prop, ha_entity_id="sensor.strom")
    client.post(f"/api/meters/{meter}/readings", json={"at": "2026-11-20T20:00:00", "value": 1000})
    ha.add("sensor.strom", "0", "Wh", device_class="energy", history=[(at(21, 19), "1012500")])
    client.put("/api/ha/settings", json={"url": "http://ha.local:8123", "token": ha.token})
    result = client.post("/api/ha/pull", json={"day": "2026-11-21"}).json()[0]
    assert result["status"] == "ok" and result["value"] == pytest.approx(1012.5)


@pytest.mark.parametrize("day, points, expected", [
    # 25.10.2026: back to CET; 20:00 local = 19:00 UTC
    (25, [(17, "100"), (18, "101"), (19, "102")], 101),
])
def test_ha_pull_at_dst_change_uses_local_time(client, ha, day, points, expected):
    prop = _property(client)
    meter = _meter(client, prop, ha_entity_id="sensor.strom")
    client.post(f"/api/meters/{meter}/readings", json={"at": "2026-10-20T20:00:00", "value": 90})
    history = [(datetime(2026, 10, day, hour, 30, tzinfo=timezone.utc), value) for hour, value in points]
    ha.add("sensor.strom", "0", "kWh", history=history)
    client.put("/api/ha/settings", json={"url": "http://ha.local:8123", "token": ha.token})
    result = client.post("/api/ha/pull", json={"day": f"2026-10-{day}"}).json()[0]
    assert result["target"] == f"2026-10-{day}T20:00:00" and result["value"] == expected


def test_ha_spring_forward_with_pull_time_in_the_gap(client, ha):
    prop = _property(client)
    meter = _meter(client, prop, ha_entity_id="sensor.strom")
    ha.add("sensor.strom", "0", "kWh", history=[(datetime(2026, 3, 29, 0, 0, tzinfo=timezone.utc), "5")])
    client.put("/api/ha/settings", json={"url": "http://ha.local:8123", "token": ha.token, "pull_time": "02:30"})
    with client.app.state.db.sessionmaker() as session:
        results = sync.pull_all(session, ha_client.HAClient("http://ha.local:8123", ha.token), time(2, 30),
                                now=datetime(2026, 3, 29, 12, 0, tzinfo=BERLIN))
    assert results[-1].target == datetime(2026, 3, 29, 2, 30) and results[-1].status == "ok"


def test_ha_catch_up_is_limited_to_the_history_window(client, ha):
    prop = _property(client)
    meter = _meter(client, prop, ha_entity_id="sensor.strom")
    client.post(f"/api/meters/{meter}/readings", json={"at": "2026-10-01T20:00:00", "value": 10})
    ha.add("sensor.strom", "0", "kWh", history=[(at(1, 0), "20")])
    client.put("/api/ha/settings", json={"url": "http://ha.local:8123", "token": ha.token})
    with client.app.state.db.sessionmaker() as session:
        results = sync.pull_all(session, ha_client.HAClient("http://ha.local:8123", ha.token), time(20, 0),
                                now=at(25, 21))
    assert [r.target.day for r in results] == list(range(16, 26))  # today + 9 missed days


def test_ha_invalid_time_zone_is_rejected_and_old_values_do_not_break_the_pull(client, ha):
    prop, meter = setup_water(client, ha, [(at(21, 19), "104050")])
    assert client.put("/api/ha/settings", json={"timezone": "Mars/Olympus"}).status_code == 422
    assert client.put("/api/ha/settings", json={"timezone": "Europe/Vienna"}).json()["timezone"] == "Europe/Vienna"
    with client.app.state.db.sessionmaker() as session:  # value stored by an older version
        from meterbook.ha import settings

        settings.put(session, "timezone", "Mars/Olympus")
        session.commit()
    assert client.post("/api/ha/pull", json={"day": "2026-11-21"}).status_code == 200
    summary = scheduler.run_once(client.app.state.db, now=at(22, 21))
    assert summary["connected"] is True


def test_ha_scheduler_survives_unreachable_home_assistant(client, monkeypatch):
    def down(request):
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(ha_client, "DEFAULT_TRANSPORT", httpx.MockTransport(down))
    prop = _property(client)
    _meter(client, prop, ha_entity_id="sensor.strom")
    client.put("/api/ha/settings", json={"url": "http://ha.local:8123", "token": "x", "push_enabled": True})
    summary = scheduler.run_once(client.app.state.db, push_due=True, now=at(21, 21))
    assert summary["pulled"] and all(r["status"] == "error" for r in summary["pulled"])
    assert summary["errors"]  # push failed, reported instead of raised
    # failed targets are not hammered again within the hour
    again = scheduler.run_once(client.app.state.db, now=at(21, 21))
    assert again["pulled"] == []


def test_ha_supervisor_token_wins_over_url_and_token(client, monkeypatch):
    seen = []

    def handler(request):
        seen.append((str(request.url), request.headers.get("Authorization")))
        return httpx.Response(200, json={"version": "2026.11.1", "time_zone": "Europe/Berlin"})

    monkeypatch.setattr(ha_client, "DEFAULT_TRANSPORT", httpx.MockTransport(handler))
    client.put("/api/ha/settings", json={"url": "http://ha.local:8123", "token": "long-lived"})
    monkeypatch.setenv("SUPERVISOR_TOKEN", "super")
    assert client.get("/api/ha/settings").json()["mode"] == "addon"
    assert client.post("/api/ha/test").json()["ok"]
    assert seen[-1] == ("http://supervisor/core/api/config", "Bearer super")


def test_ha_push_falling_meter_is_no_total_increasing(client, ha):
    prop = _property(client)
    tank = _meter(client, prop, kind="oil", name="Öltank", unit="l", direction="falling")
    for day, value in ((1, 3000), (15, 2800)):
        client.post(f"/api/meters/{tank}/readings", json={"at": f"2026-11-{day:02d}T08:00:00", "value": value})
    rising = _meter(client, prop, kind="water_cold", name="Wasser", unit="m³")
    client.post(f"/api/meters/{rising}/readings", json={"at": "2026-11-01T08:00:00", "value": 5})
    client.put("/api/ha/settings", json={"url": "http://ha.local:8123", "token": ha.token})
    assert client.post("/api/ha/push").json()["errors"] == []
    assert ha.pushed[f"sensor.meterbook_oltank_{tank}_reading"]["attributes"]["state_class"] == "total"
    assert ha.pushed[f"sensor.meterbook_wasser_{rising}_reading"]["attributes"]["state_class"] == "total_increasing"


def test_ha_push_never_sends_nan(client, ha, monkeypatch):
    from meterbook.ha import push

    monkeypatch.setattr(push, "sensors_for_property", lambda session, pid: [
        ("sensor.meterbook_x", float("nan"), {"low": float("inf"), "friendly_name": "x"})])
    _property(client)
    client.put("/api/ha/settings", json={"url": "http://ha.local:8123", "token": ha.token})
    assert client.post("/api/ha/push").json()["errors"] == []
    assert ha.pushed["sensor.meterbook_x"] == {"state": "unknown", "attributes": {"low": None, "friendly_name": "x"}}


def test_ha_pull_leaves_virtual_meters_alone(client, ha):
    prop, meter = setup_water(client, ha, [(at(21, 19), "104050")])
    virtual = _meter(client, prop, kind="water_cold", name="Rest", unit="m³", formula=f"[{meter}] * 1",
                     ha_entity_id="sensor.wasser")
    results = client.post("/api/ha/pull", json={"day": "2026-11-21"}).json()
    assert [r["meter_id"] for r in results] == [meter]
    assert client.get(f"/api/meters/{virtual}/readings").json() == []


def test_ha_review_confirm_and_reject(client, ha):
    prop, meter = setup_water(client, ha, [(at(21, 19), "90000"), (at(22, 19), "104300")])
    falling = client.post("/api/ha/pull", json={"day": "2026-11-21"}).json()[0]
    assert falling["status"] == "review"
    assert client.patch(f"/api/readings/{falling['reading_id']}", json={"status": "bogus"}).status_code == 422
    assert client.patch(f"/api/readings/{falling['reading_id']}", json={"status": "rejected"}).status_code == 200
    assert client.get(f"/api/ha/review/{prop}").json() == []
    # rejected values are not pulled again
    assert client.post("/api/ha/pull", json={"day": "2026-11-21"}).json()[0]["status"] == "skipped"
    ok = client.post("/api/ha/pull", json={"day": "2026-11-22"}).json()[0]
    assert ok["status"] == "ok"


# --- API robustness -----------------------------------------------------------------------------


def _stats_ok(client, prop):
    assert client.get(f"/api/properties/{prop}/overview").status_code == 200
    for m in client.get(f"/api/properties/{prop}/meters").json():
        assert client.get(f"/api/meters/{m['id']}/statistics").status_code in (200, 422)


def test_unknown_meter_kind_or_direction_is_rejected(client):
    prop = _property(client)
    meter = _meter(client, prop)
    client.post(f"/api/meters/{meter}/readings", json={"at": "2026-01-01T00:00:00", "value": 1})
    for bad in ({"kind": "bogus"}, {"direction": "sideways"}):
        assert client.post(f"/api/properties/{prop}/meters",
                           json={"kind": "electricity", "name": "x", "unit": "kWh"} | bad).status_code == 422
        assert client.patch(f"/api/meters/{meter}", json=bad).status_code == 422
    for null in ("name", "kind", "unit", "direction", "tariff"):
        assert client.patch(f"/api/meters/{meter}", json={null: None}).status_code == 422
    assert client.post(f"/api/properties/{prop}/contracts", json={"kind": "bogus", "name": "x"}).status_code == 422
    _stats_ok(client, prop)


def test_readings_reject_nan_bad_status_null_and_absurd_dates(client):
    prop = _property(client)
    meter = _meter(client, prop)
    url = f"/api/meters/{meter}/readings"
    assert client.post(url, json={"at": "2026-01-01T00:00:00", "value": "NaN"}).status_code == 422
    assert client.post(url, json={"at": "2026-01-01T00:00:00", "value": 1, "status": "bogus"}).status_code == 422
    assert client.post(url, json={"at": "9999-12-31T23:59:59", "value": 1}).status_code == 422
    assert client.post(url, json={"at": "0202-01-01T00:00:00", "value": 1}).status_code == 422
    rid = client.post(url, json={"at": "2026-01-01T00:00:00+01:00", "value": 1}).json()["id"]
    assert client.get(url).json()[0]["at"] == "2026-01-01T00:00:00"
    for body in ({"at": None}, {"value": None}, {"status": None}, {"status": "bogus"}, {"at": "9999-01-01T00:00:00"}):
        assert client.patch(f"/api/readings/{rid}", json=body).status_code == 422
    batch = client.post("/api/readings/batch", json={"at": "2026-02-01T00:00:00",
                                                     "items": [{"meter_id": meter, "value": "Infinity"}]})
    assert batch.status_code == 422
    assert client.post(f"/api/properties/{prop}/contracts", json={
        "kind": "electricity", "name": "x", "start": "2026-01-01",
        "price_changes": [{"valid_from": "2026-06-01", "unit_price_ct": "NaN"}]}).status_code == 422
    assert client.post(f"/api/properties/{prop}/exceptions",
                       json={"start": "0001-01-01", "end": "9999-12-31", "label": "x"}).status_code == 422
    _stats_ok(client, prop)


def test_deleting_a_meter_used_in_a_formula_is_refused(client):
    prop = _property(client)
    main = _meter(client, prop, name="Haus")
    hp = _meter(client, prop, kind="heat_pump", name="WP")
    virtual = _meter(client, prop, name="Ohne WP", formula=f"[{main}] - [{hp}]")
    r = client.delete(f"/api/meters/{hp}")
    assert r.status_code == 409 and "Ohne WP" in r.json()["detail"]
    client.delete(f"/api/meters/{virtual}")
    assert client.delete(f"/api/meters/{hp}").status_code == 204


def test_deleting_meters_and_properties_keeps_the_rest_working(client, ha):
    prop, meter = setup_water(client, ha, [(at(21, 19), "104050")])
    client.post("/api/ha/pull", json={"day": "2026-11-21"})
    old = _meter(client, prop, kind="water_cold", name="Alt", unit="m³", successor_id=meter, retired=True)
    client.post(f"/api/meters/{old}/readings", json={"at": "2025-01-01T00:00:00", "value": 50})
    sub = _meter(client, prop, kind="water_cold", name="Garten", unit="m³", parent_id=meter)
    client.post(f"/api/properties/{prop}/contracts", json={"kind": "water_cold", "name": "W", "start": "2025-01-01"})
    assert client.delete(f"/api/meters/{meter}").status_code == 204
    assert client.get(f"/api/meters/{old}").json()["successor_id"] is None
    assert client.get(f"/api/meters/{sub}").json()["parent_id"] is None
    assert client.get("/api/ha/log").status_code == 200
    _stats_ok(client, prop)
    assert client.delete(f"/api/properties/{prop}").status_code == 204
    assert client.get("/api/properties").json() == []
    assert client.get(f"/api/ha/review/{prop}").json() == []
    assert client.get(f"/api/properties/{prop}").status_code == 404
    assert client.get(f"/api/meters/{old}").status_code == 404
    assert client.delete(f"/api/properties/{prop}").status_code == 404


def test_unknown_api_route_is_404_not_the_app_page(tmp_path, monkeypatch):
    static = tmp_path / "dist"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("<html><head><title>m</title></head></html>", encoding="utf-8")
    monkeypatch.setenv("METERBOOK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("METERBOOK_STATIC_DIR", str(static))
    app = TestClient(create_app(f"sqlite:///{tmp_path / 't.sqlite'}", run_scheduler=False))
    assert app.get("/api/nope").status_code == 404
    page = app.get("/meters/3", headers={"X-Ingress-Path": "/api/hassio_ingress/abc"})
    assert page.status_code == 200 and '<base href="/api/hassio_ingress/abc/">' in page.text
    assert '<base href="/">' in app.get("/").text


@pytest.mark.parametrize(("headers", "base"), [
    # Home Assistant 2026.12+: X-Forwarded-Prefix, X-Ingress-Path (deprecated) carries the same value
    ({"X-Forwarded-Prefix": "/api/hassio_ingress/new/", "X-Ingress-Path": "/api/hassio_ingress/new"},
     "/api/hassio_ingress/new/"),
    ({"X-Forwarded-Prefix": "/api/hassio_ingress/new"}, "/api/hassio_ingress/new/"),
    ({"X-Ingress-Path": "/api/hassio_ingress/old"}, "/api/hassio_ingress/old/"),
    # never a base on another site: older Home Assistant releases pass on a prefix the client sent
    ({"X-Forwarded-Prefix": "//evil.example/x"}, "/"),
    ({"X-Forwarded-Prefix": "https://evil.example/"}, "/"),
    ({"X-Ingress-Path": "/a\\b"}, "/"),
])
def test_app_page_base_follows_the_ingress_prefix(tmp_path, monkeypatch, headers, base):
    static = tmp_path / "dist"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("<html><head><title>m</title></head></html>", encoding="utf-8")
    monkeypatch.setenv("METERBOOK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("METERBOOK_STATIC_DIR", str(static))
    app = TestClient(create_app(f"sqlite:///{tmp_path / 't.sqlite'}", run_scheduler=False))
    assert f'<base href="{base}">' in app.get("/meters/3", headers=headers).text


def test_onboarding_double_submit_and_abort(client):
    assert client.get("/api/onboarding").json()["auto_start"] is True
    for _ in range(2):
        assert client.put("/api/onboarding", json={"state": "started", "step": "property"}).status_code == 200
    _property(client)
    state = client.get("/api/onboarding").json()
    assert state["state"] == "started" and state["step"] == "property" and state["auto_start"] is False
    assert client.put("/api/onboarding", json={"state": "done", "step": "x"}).json()["step"] is None
    assert client.put("/api/onboarding", json={"state": "started", "step": "x" * 41}).status_code == 422


def test_csv_absurd_dates_are_errors():
    raw = b"zaehler;art;zeitpunkt;stand\nStrom;Strom;31.12.9999;5\nStrom;Strom;0202-01-01;5\nStrom;Strom;01.01.2026;5\n"
    result = csv_import.parse(raw)
    assert [e.code for e in result.errors] == ["csv.bad_date", "csv.bad_date"]
    assert len(result.meters[0].readings) == 1


def test_property_area_and_persons_must_be_positive(client):
    for bad in ({"living_area": 0}, {"living_area": -5}, {"household_size": 0}, {"household_size": -1}):
        assert client.post("/api/properties", json={"title": "x"} | bad).status_code == 422
    prop = client.post("/api/properties", json={"title": "x", "living_area": None, "household_size": None})
    assert prop.status_code == 201
    pid = prop.json()["id"]
    assert client.put(f"/api/properties/{pid}", json={"title": "x", "household_size": 0}).status_code == 422
    ok = client.put(f"/api/properties/{pid}", json={"title": "x", "living_area": 120.5, "household_size": 3}).json()
    assert ok["living_area"] == 120.5 and ok["household_size"] == 3
