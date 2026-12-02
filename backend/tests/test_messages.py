"""Translatable backend messages: Msg, codes in API responses and the sync log."""

import copy
import json
import pickle
import sqlite3
from datetime import date, datetime
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from meterbook.db import Database
from meterbook.domain.model import MeterKind
from meterbook.ha import client as ha_client
from meterbook.importers import csv_import, ehwplus
from meterbook.main import create_app
from meterbook.messages import Msg, as_msg, code_of, codes, fields, from_legacy_text, join

from test_home_assistant import FakeHA, at, setup_water

SAMPLE = Path(__file__).parent / "fixtures" / "ehwplus_sample.json"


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
    return TestClient(create_app(f"sqlite:///{tmp_path / 't.sqlite'}", run_scheduler=False))


# --- Msg ------------------------------------------------------------------------


def test_msg_is_a_string_with_code_and_params():
    m = Msg("csv.bad_date", "Line 3: date “x” not recognised", line=3, at=date(2026, 1, 2),
            ts=datetime(2026, 1, 2, 20, 0), kind=MeterKind.WATER_COLD)
    assert isinstance(m, str) and m == "Line 3: date “x” not recognised" and "date" in m
    assert m.code == "csv.bad_date"
    assert m.params == {"line": 3, "at": "2026-01-02", "ts": "2026-01-02T20:00:00", "kind": "water_cold"}
    assert m.as_dict() == {"code": "csv.bad_date", "params": m.params}
    assert json.dumps([m]) == json.dumps(["Line 3: date “x” not recognised"])
    for clone in (copy.deepcopy(m), pickle.loads(pickle.dumps(m))):
        assert clone == m and clone.code == m.code and clone.params == m.params


def test_plain_strings_get_code_text_and_joining():
    assert codes(["frei", Msg("a.b", "A", n=1)]) == [
        {"code": "text", "params": {"text": "frei"}}, {"code": "a.b", "params": {"n": 1}}]
    assert code_of(None) is None and as_msg("x").code == "text"
    assert fields("message", None) == {"message_code": None, "message_params": None}
    assert fields("label", Msg("x.y", "Y", v=2.5)) == {"label_code": "x.y", "label_params": {"v": 2.5}}
    empty = Msg("weather.updated", "aktualisiert")
    assert join([], empty=empty) is empty
    one = Msg("a", "A")
    assert join([one]) is one
    both = join([one, "frei"])
    assert both == "A; frei" and both.code == "joined"
    assert both.params == {"parts": [{"code": "a", "params": {}}, {"code": "text", "params": {"text": "frei"}}]}


# --- imports ----------------------------------------------------------------------


def test_ehwplus_warnings_carry_codes():
    result = ehwplus.parse(SAMPLE.read_text(encoding="utf-8"))
    by_code = {w.code: w for w in result.warnings}
    assert [w.params for w in result.warnings if w.code == "ehw.litres_converted"] == [{"meter": "Wasser"}, {"meter": "Gas"}]
    low = by_code["ehw.base_price_low"]
    assert low.params == {"contract": "Gas günstig", "start": "2023-01-01", "price": 9.0, "currency": "EUR", "months": 12}
    assert "standing charge of 9 € " in low
    assert by_code["ehw.heat_pump_as_submeter"].params == {"meter": "Wärmepumpe", "parent": "Strom neu"}


def test_ehwplus_unknown_kind_and_anomaly_codes():
    data = json.loads(SAMPLE.read_text(encoding="utf-8"))
    data["counters"][0]["counterType"] = "SOMETHING"
    data["counters"][0]["direction"] = "SIDEWAYS"
    result = ehwplus.parse(data)
    unknown = next(w for w in result.warnings if w.code == "ehw.meter_unknown_kind")
    assert unknown.params["raw"] == "SOMETHING"
    assert next(w for w in result.warnings if w.code == "ehw.unknown_direction").params["raw"] == "SIDEWAYS"
    assert all(isinstance(w, Msg) and w.code.startswith("ehw.") for w in result.warnings)


def test_ehwplus_preview_returns_warning_codes(client):
    with SAMPLE.open("rb") as f:
        body = client.post("/api/import/ehwplus/preview", files={"file": ("s.json", f, "application/json")}).json()
    assert len(body["warning_codes"]) == len(body["warnings"]) > 0
    assert body["warning_codes"][0] == {"code": "ehw.litres_converted", "params": {"meter": "Wasser"}}


def test_csv_errors_and_warnings_carry_codes():
    raw = ("zaehler;art;zeitpunkt;stand\n"
           "Strom;Strom;01.01.2026;100\n"
           "Strom;Strom;kein Datum;110\n"
           "Strom;Strom;01.02.2026;abc\n"
           "Strom;Plasma;01.03.2026;120\n"
           ";;01.03.2026;120\n"
           "Strom;Strom;01.04.2026;90\n").encode()
    result = csv_import.parse(raw)
    assert [(e.code, e.params) for e in result.errors] == [
        ("csv.bad_date", {"line": 3, "text": "kein Datum"}),
        ("csv.bad_number", {"line": 4, "text": "abc"}),
        ("csv.unknown_kind", {"line": 5, "kind": "Plasma"}),
        ("csv.meter_name_missing", {"line": 6}),
    ]
    assert [(w.code, w.params) for w in result.warnings] == [
        ("csv.value_drops", {"meter": "Strom", "at": "2026-04-01", "previous": 100.0, "value": 90.0})]
    assert csv_import.parse(b"").errors[0].code == "csv.empty_file"
    assert csv_import.parse(b"2026-01-01,1\n").errors[0].code == "csv.no_meter_column"


def test_csv_preview_returns_codes(client):
    prop = client.post("/api/properties", json={"title": "Haus"}).json()["id"]
    raw = "zaehler;zeitpunkt;stand\nNeu;01.01.2026;1\nNeu;xx;2\n".encode()
    body = client.post("/api/import/csv/preview", data={"property_id": prop},
                       files={"file": ("x.csv", raw, "text/csv")}).json()
    assert body["error_codes"] == [{"code": "csv.bad_date", "params": {"line": 3, "text": "xx"}}]
    assert body["warning_codes"] == []
    meter = body["meters"][0]
    assert meter["action"] == "error" and meter["problem_code"] == "csv.kind_missing"
    assert meter["problem_params"] == {} and "kind" in meter["problem"]


# --- readings and plausibility -------------------------------------------------------


def test_reading_post_returns_warning_codes(client):
    prop = client.post("/api/properties", json={"title": "Haus"}).json()["id"]
    meter = client.post(f"/api/properties/{prop}/meters", json={"kind": "water_cold", "name": "W", "unit": "m³"}).json()
    client.post(f"/api/meters/{meter['id']}/readings", json={"at": "2026-01-01T08:00:00", "value": 100})
    out = client.post(f"/api/meters/{meter['id']}/readings", json={"at": "2026-02-01T08:00:00", "value": 90}).json()
    assert len(out["warnings"]) == 1 and "drops" in out["warnings"][0]
    assert out["warning_codes"] == [{"code": "value_dropped", "params": {"previous": 100.0, "value": 90.0, "unit": "m³"}}]
    ok = client.post(f"/api/meters/{meter['id']}/readings", json={"at": "2026-03-01T08:00:00", "value": 120}).json()
    assert ok["warnings"] == [] and ok["warning_codes"] == []
    batch = client.post("/api/readings/batch", json={"at": "2026-04-01T08:00:00", "items": [
        {"meter_id": meter["id"], "value": 110}, {"meter_id": 99999, "value": 1}, {"meter_id": meter["id"]}]}).json()
    assert batch[0]["reading"]["warning_codes"][0]["code"] == "value_dropped"
    assert batch[1]["error_code"] == "reading.meter_not_found" and batch[1]["error_params"] == {"meter_id": 99999}
    assert batch[2]["error_code"] == "reading.value_required"


# --- Home Assistant ------------------------------------------------------------------


def test_ha_pull_with_wrong_unit_returns_unit_mismatch(client, ha):
    prop, meter = setup_water(client, ha, [(at(21, 19), "5")], unit="kWh")
    result = client.post("/api/ha/pull", json={"day": "2026-11-21"}).json()[0]
    assert result["status"] == "error" and "Unit" in result["message"]
    assert result["message_code"] == "unit_mismatch"
    assert result["message_params"] == {"unit": "kWh", "meter_unit": "m³"}
    log = client.get("/api/ha/log").json()[0]
    assert log["message_code"] == "unit_mismatch" and log["message_params"] == {"unit": "kWh", "meter_unit": "m³"}
    with client.app.state.db.sessionmaker() as session:
        from meterbook import models

        row = session.query(models.SyncLog).one()
        assert row.code == "unit_mismatch" and row.params == {"unit": "kWh", "meter_unit": "m³"}


def test_ha_pull_codes_for_ok_review_skip_and_invalid(client, ha):
    prop, meter = setup_water(client, ha, [(at(21, 19), "104050"), (at(22, 19), "104060000"),
                                           (at(23, 19), "unavailable")])
    ok = client.post("/api/ha/pull", json={"day": "2026-11-21"}).json()[0]
    assert ok["status"] == "ok" and ok["message_code"] == "accepted" and ok["message_params"] == {}
    again = client.post("/api/ha/pull", json={"day": "2026-11-21"}).json()[0]
    assert again["message_code"] == "already_pulled"
    review = client.post("/api/ha/pull", json={"day": "2026-11-22"}).json()[0]
    assert review["status"] == "review" and review["message_code"] == "consumption_high"
    assert set(review["message_params"]) == {"daily", "unit", "typical", "limit"}
    assert review["message_params"]["unit"] == "m³" and review["message_params"]["daily"] > 1000
    bad = client.post("/api/ha/pull", json={"day": "2026-11-23"}).json()[0]
    assert bad["message_code"] == "sensor_invalid_state" and bad["message_params"] == {"state": "unavailable"}
    codes_in_log = {row["message_code"] for row in client.get("/api/ha/log").json()}
    assert codes_in_log == {"accepted", "consumption_high", "sensor_invalid_state"}


def test_ha_connection_test_and_client_errors_have_codes(client, ha):
    first = client.post("/api/ha/test").json()
    assert first["message_code"] == "ha.missing_credentials"
    client.put("/api/ha/settings", json={"url": "http://ha.local:8123", "token": "wrong"})
    denied = client.post("/api/ha/test").json()
    assert denied["ok"] is False and denied["message_code"] == "ha.unauthorized" and "token" in denied["message"]
    client.put("/api/ha/settings", json={"token": ha.token})
    assert client.post("/api/ha/test").json()["message_code"] == "ha.connected"


def test_old_sync_log_rows_fall_back_to_text(client, ha):
    from meterbook import models

    prop, meter = setup_water(client, ha, [])
    with client.app.state.db.sessionmaker() as session:
        session.add(models.SyncLog(meter_id=meter, target=datetime(2026, 11, 1, 20), entity_id="sensor.wasser",
                                   status="error", message="alter Text"))
        session.commit()
    row = client.get("/api/ha/log").json()[0]
    assert row["message_code"] == "text" and row["message_params"] == {"text": "alter Text"}


def test_sync_log_columns_are_added_to_old_databases(tmp_path):
    path = tmp_path / "old.sqlite"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE sync_log (id INTEGER PRIMARY KEY, at DATETIME, meter_id INTEGER, target DATETIME, "
                "entity_id VARCHAR(200), status VARCHAR(20), message TEXT)")
    con.commit()
    con.close()
    Database(f"sqlite:///{path}").create_all()
    cols = {row[1] for row in sqlite3.connect(path).execute("PRAGMA table_info(sync_log)")}
    assert {"code", "params"} <= cols


# --- forecast model, labels ------------------------------------------------------------


def test_temperature_reason_and_bucket_label_codes(client):
    prop = client.post("/api/properties", json={"title": "Haus"}).json()["id"]
    meter = client.post(f"/api/properties/{prop}/meters", json={"kind": "heat_pump", "name": "WP", "unit": "kWh"}).json()
    for at_, value in (("2026-01-01T00:00:00", 0), ("2026-02-01T00:00:00", 500)):
        client.post(f"/api/meters/{meter['id']}/readings", json={"at": at_, "value": value})
    stats = client.get(f"/api/meters/{meter['id']}/statistics", params={"period": "month"}).json()
    assert stats["temperature_reason"] == "heating" and stats["temperature_reason_code"] == "temp.heating"
    january = stats["buckets"][0]
    assert january["label"] == "01/2026" and january["label_code"] == "period.month"
    assert january["label_params"] == {"year": 2026, "month": 1, "start": "2026-01-01"}
    model = client.get(f"/api/meters/{meter['id']}/forecast-model").json()
    assert model["reason_code"] == "temp.heating" and model["auto_reason_code"] == "temp.heating"
    client.patch(f"/api/meters/{meter['id']}", json={"temperature_dependent": "no"})
    model = client.get(f"/api/meters/{meter['id']}/forecast-model").json()
    assert model["reason_code"] == "temp.manual" and model["auto_reason_code"] == "temp.heating"
    custom = client.get(f"/api/meters/{meter['id']}/statistics",
                        params={"period": "custom", "start": "2026-01-01", "end": "2026-01-31"}).json()
    assert custom["buckets"][0]["label_params"] == {"start": "2026-01-01", "end": "2026-01-31"}


def test_weather_refresh_message_code(client):
    prop = client.post("/api/properties", json={"title": "Haus"}).json()["id"]
    out = client.post(f"/api/properties/{prop}/weather/refresh").json()
    assert out["message_code"] == "weather.no_location" and out["message_params"] == {}


def test_room_without_name_code(client):
    prop = client.post("/api/properties", json={"title": "Haus"}).json()["id"]
    meter = client.post(f"/api/properties/{prop}/meters", json={"kind": "electricity", "name": "S", "unit": "kWh"}).json()
    for at_, value in (("2026-01-01T00:00:00", 0), ("2026-02-01T00:00:00", 100)):
        client.post(f"/api/meters/{meter['id']}/readings", json={"at": at_, "value": value})
    rooms = client.get(f"/api/properties/{prop}/rooms/statistics",
                       params={"start": "2026-01-01", "end": "2026-01-31"}).json()
    assert rooms[0]["name"] == "No room" and rooms[0]["name_code"] == "room.none"


def test_consumer_labels_have_codes():
    from meterbook.domain.consumers import labels, parse_setup

    hh = parse_setup({"version": 2, "heating": [{"type": "hp_air", "cooling": True}],
                      "hot_water": [{"type": "electric_boiler"}], "ev": [{}, {"name": "Zoe"}],
                      "other": [{"name": "Sauna"}, {}], "pv": {"kwp": 8}}, 2, 120)
    names = labels(hh)
    got = {k: (v.code, v.params) for k, v in names.items()}
    assert got["household"] == ("consumer.household", {})
    assert got["heating:0"] == ("consumer.heating", {"type": "hp_air"})
    assert names["heating:0"] == "Heating: air-source heat pump"
    assert got["hp_cooling:0"] == ("consumer.hp_cooling", {"type": "hp_air"})
    assert got["hot_water:0"] == ("consumer.hot_water", {"type": "electric_boiler"})
    assert got["ev:0"] == ("consumer.ev", {"n": 1}) and names["ev:0"] == "EV 1"
    assert got["ev:1"] == ("consumer.named", {"name": "Zoe"})
    assert got["other:0"] == ("consumer.named", {"name": "Sauna"})
    assert got["other:1"] == ("consumer.other", {"n": 2})
    assert got["pv"] == ("consumer.pv_self_use", {}) and got["rest"] == ("consumer.rest", {})


def test_breakdown_items_have_label_codes():
    from meterbook.domain.consumers import labels, parse_setup
    from meterbook.household_api import _breakdown

    names = labels(parse_setup({"version": 2, "pv": {"kwp": 8}}, 2, 120))
    items = _breakdown({"household": 1000.0, "pv": 300.0, "submeter": 50.0, "x": 0.001, "frei": 5.0}, names,
                       "feed_in")
    assert [(i["key"], i["label"], i["label_code"], i["label_params"]) for i in items] == [
        ("household", "Household (base load)", "consumer.household", {}),
        ("pv", "PV feed-in", "consumer.pv_feed_in", {}),
        ("submeter", "Submeter (measured)", "consumer.submeter", {}),
        ("frei", "frei", "text", {"text": "frei"}),
    ]


# --- stored texts without code, HTTP error codes, frontend catalogue ---------------------------------


@pytest.mark.parametrize("text, code, params", [
    # German texts written by older versions
    ("übernommen", "accepted", {}),
    ("bereits abgerufen", "already_pulled", {}),
    ("Sensor meldet „unavailable“", "sensor_invalid_state", {"state": "unavailable"}),
    ("Einheit „kWh“ passt nicht zum Zähler (m³)", "unit_mismatch", {"unit": "kWh", "meter_unit": "m³"}),
    ("Zählerstand fällt von 100 auf 90 m³", "value_dropped", {"previous": 100.0, "value": 90.0, "unit": "m³"}),
    ("Verbrauch 12.5 kWh/Tag ist ungewöhnlich hoch (üblich 4, Grenze 8)", "consumption_high",
     {"daily": 12.5, "unit": "kWh", "typical": 4.0, "limit": 8.0}),
    ("Home Assistant lehnt den Zugriff ab (Token ungültig?)", "ha.unauthorized", {}),
    ("Home Assistant meldet Fehler 500", "ha.http_error", {"status": 500}),
    # the English fallback texts of the same messages
    ("accepted", "accepted", {}),
    ("already fetched", "already_pulled", {}),
    ("Sensor reports “unavailable”", "sensor_invalid_state", {"state": "unavailable"}),
    ("Unit “kWh” does not match the meter (m³)", "unit_mismatch", {"unit": "kWh", "meter_unit": "m³"}),
    ("Meter reading drops from 100 to 90 m³", "value_dropped", {"previous": 100.0, "value": 90.0, "unit": "m³"}),
    ("Consumption of 12.5 kWh/day is unusually high (typical 4, limit 8)", "consumption_high",
     {"daily": 12.5, "unit": "kWh", "typical": 4.0, "limit": 8.0}),
    ("Home Assistant denies access (invalid token?)", "ha.unauthorized", {}),
    ("Home Assistant reports error 500", "ha.http_error", {"status": 500}),
])
def test_stored_texts_without_code_get_their_code(text, code, params):
    msg = from_legacy_text(text)
    assert (msg.code, msg.params, str(msg)) == (code, params, text)


def test_stored_joined_texts_without_code():
    old = from_legacy_text("Ablesung zu diesem Zeitpunkt vorhanden; Kein Zahlenwert: „x“")
    new = from_legacy_text("A reading already exists for this time; Not a number: “x”")
    for msg in (old, new):
        assert msg.code == "joined"
        assert msg.params["parts"] == [{"code": "reading_exists", "params": {}},
                                       {"code": "not_a_number", "params": {"state": "x"}}]


def test_old_german_sync_log_rows_get_their_code(client, ha):
    from meterbook import models

    prop, meter = setup_water(client, ha, [])
    with client.app.state.db.sessionmaker() as session:
        session.add(models.SyncLog(meter_id=meter, target=datetime(2026, 11, 1, 20), entity_id="sensor.wasser",
                                   status="error", message="Einheit „kWh“ passt nicht zum Zähler (m³)"))
        session.commit()
    row = client.get("/api/ha/log").json()[0]
    assert row["message_code"] == "unit_mismatch" and row["message_params"] == {"unit": "kWh", "meter_unit": "m³"}


def test_http_errors_of_ha_household_and_weather_routes_carry_codes(client):
    prop = client.post("/api/properties", json={"title": "House"}).json()["id"]
    r = client.post("/api/ha/push")
    assert r.status_code == 409 and r.json()["detail_code"] == "ha.not_connected"
    r = client.put("/api/ha/settings", json={"url": "ftp://ha.local"})
    assert r.status_code == 422 and r.json()["detail_code"] == "ha.url_scheme"
    r = client.put("/api/ha/settings", json={"timezone": "Mars/Olympus"})
    assert r.status_code == 422 and r.json()["detail_code"] == "ha.unknown_time_zone"
    assert r.json()["detail_params"] == {"name": "Mars/Olympus"}
    r = client.get("/api/ha/properties/999/connection")
    assert r.status_code == 404 and r.json()["detail_code"] == "error.not_found"
    r = client.put(f"/api/properties/{prop}/setup", json={"setup": {"heating": [{"type": "coal"}]}})
    assert r.status_code == 422 and r.json()["detail_code"] == "household.unknown_value"
    assert r.json()["detail"].startswith("heating.type: ")  # the frontend maps the error to the field by this prefix
    r = client.put(f"/api/properties/{prop}/setup", json={"latitude": 51.31})
    assert r.status_code == 422 and r.json()["detail_code"] == "location.lat_lon_together"
    r = client.post(f"/api/properties/{prop}/location/from-ha")
    assert r.status_code == 409 and r.json()["detail_code"] == "ha.not_connected"
    r = client.get(f"/api/properties/{prop}/weather", params={"period": "year"})
    assert r.status_code == 422 and r.json()["detail_code"] == "error.invalid_choice"


def test_formula_errors_carry_codes(client):
    prop = client.post("/api/properties", json={"title": "House"}).json()["id"]
    r = client.post(f"/api/properties/{prop}/meters", json={"kind": "electricity", "name": "V", "unit": "kWh",
                                                            "formula": "2 + 3"})
    body = r.json()
    assert r.status_code == 422 and body["detail_code"] == "meter.formula_invalid"
    assert body["detail_params"]["cause"] == {"code": "formula.no_meter", "params": {}}


def test_backend_message_codes_are_in_the_frontend_catalogue():
    import re

    locales = Path(__file__).parents[2] / "frontend" / "src" / "i18n" / "locales"
    if not locales.is_dir():
        pytest.skip("frontend not checked out")
    source = Path(__file__).parents[1] / "src" / "meterbook"
    used = {m[1] for p in source.rglob("*.py") for m in re.finditer(r'Msg\(\s*"([\w.:]+)"', p.read_text("utf-8"))}
    used -= {"text", "joined"}
    for lang in ("de", "en"):
        catalogue = json.loads((locales / lang / "msg.json").read_text("utf-8"))
        assert sorted(used - catalogue.keys()) == [], lang
