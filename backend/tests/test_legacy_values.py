"""Old (German) identifiers: stored setups are migrated at startup, old clients keep working."""

import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from meterbook.db import Database
from meterbook.domain import legacy_values as L
from meterbook.domain.consumers import labels as consumer_labels
from meterbook.domain.consumers import parse_setup
from meterbook.domain.setup import Setup
from meterbook.household_api import _label
from meterbook.main import create_app

GERMAN_SETUP = {
    "version": 2,
    "household": {"persons": 3, "profile": "viele_geraete", "cooking": "strom", "water_usage": "sparsam"},
    "heating": [
        {"type": "gas_alt", "standard": "unsaniert", "flow": "heizkoerper", "until": "2024-12-31"},
        {"type": "wp_luft", "metering": "submeter", "flow": "fussboden", "standard": "neubau_2016", "cooling": True,
         "since": "2025-01-01"},
    ],
    "hot_water": [{"type": "solar", "backup": "elektroboiler", "usage": "hoch",
                   "solar_thermal": {"enabled": True, "collector": "roehre", "orientation": "suedwest"}}],
    "pool": {"enabled": True, "heating": "haus_wp"},
    "ev": [{"name": "Zoe", "charging_days": "wochenende"}],
    "cooling": {"enabled": True, "usage": "oft"},
    "pv": {"kwp": 8, "orientation": "ost_west"},
    "other": [{"name": "Sauna", "kwh_year": 600, "season": "ganzjaehrig", "carrier": "strom"},
              {"name": "Teich", "watt": 60, "season": "sommer", "carrier": "wasser"}],
}
ENGLISH_SETUP = {
    "version": 2,
    "household": {"persons": 3, "profile": "high", "cooking": "electric", "water_usage": "low"},
    "heating": [
        {"type": "gas_old", "standard": "unrenovated", "flow": "radiator", "until": "2024-12-31"},
        {"type": "hp_air", "metering": "submeter", "flow": "underfloor", "standard": "new_2016", "cooling": True,
         "since": "2025-01-01"},
    ],
    "hot_water": [{"type": "solar", "backup": "electric_boiler", "usage": "high",
                   "solar_thermal": {"enabled": True, "collector": "tube", "orientation": "southwest"}}],
    "pool": {"enabled": True, "heating": "house_heat_pump"},
    "ev": [{"name": "Zoe", "charging_days": "weekends"}],
    "cooling": {"enabled": True, "usage": "often"},
    "pv": {"kwp": 8, "orientation": "east_west"},
    "other": [{"name": "Sauna", "kwh_year": 600, "season": "all_year", "carrier": "electricity"},
              {"name": "Teich", "watt": 60, "season": "summer", "carrier": "water"}],
}


def test_normalize_setup_maps_every_field_and_is_idempotent():
    new, changed = L.normalize_setup(GERMAN_SETUP)
    assert changed and new == ENGLISH_SETUP
    assert GERMAN_SETUP["heating"][0]["type"] == "gas_alt"  # input untouched
    assert L.normalize_setup(ENGLISH_SETUP) == (ENGLISH_SETUP, False)
    # the flat first format was English from the start; empty and odd input pass through
    flat = {"heating": "heat_pump", "hot_water": "heat_pump", "pv_kwp": 5}
    assert L.normalize_setup(flat) == (flat, False)
    assert L.normalize_setup(None) == (None, False)
    assert L.normalize_setup({"version": 2, "heating": None, "other": [None]})[1] is False


def test_every_old_value_has_a_distinct_english_one():
    for path, table in L.SETUP_VALUES.items():
        assert not set(table) & set(table.values()), path  # an old value never is a new one (idempotent)
    assert L.consumer_key("heizung:0~hilfsenergie") == "heating:0~aux"
    assert L.consumer_key("weitere:abc") == "other:abc"
    assert L.consumer_key("unterzaehler") == "submeter"
    assert L.consumer_key("pv") == "pv"


def test_german_setup_gives_the_same_model_as_the_english_one():
    old, new = parse_setup(GERMAN_SETUP, 3, 140), parse_setup(ENGLISH_SETUP, 3, 140)
    assert [(c.key, c.group, c.data) for c in old.consumers] == [(c.key, c.group, c.data) for c in new.consumers]
    assert [c.key for c in new.consumers] == ["household", "heating:0", "heating:1", "hp_cooling:1", "hot_water:0",
                                              "pool", "ev:0", "air_conditioning", "pv", "other:0", "other:1"]
    assert Setup.from_dict(GERMAN_SETUP) == Setup.from_dict(ENGLISH_SETUP)
    assert Setup.from_dict(GERMAN_SETUP).heating == "heat_pump"


def test_first_setup_format_still_parses():
    hh = parse_setup({"heating": "heat_pump", "heat_pump_metering": "separate", "hot_water": "electric_boiler"}, 2, 100)
    assert [c.data.get("type") for c in hh.consumers if c.group in ("heating", "hot_water")] == ["hp_air",
                                                                                                  "electric_boiler"]
    assert hh.hp_metering == "separate"


def _stored_setup(path, prop_id: int) -> dict:
    with sqlite3.connect(path) as conn:
        return json.loads(conn.execute("SELECT setup FROM property WHERE id = ?", (prop_id,)).fetchone()[0])


def test_old_database_is_migrated_at_startup(tmp_path, monkeypatch):
    monkeypatch.setenv("METERBOOK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("METERBOOK_STATIC_DIR", str(tmp_path / "no-frontend"))
    db_path = tmp_path / "old.sqlite"
    Database(f"sqlite:///{db_path}").create_all()  # tables as an older version left them
    with sqlite3.connect(db_path) as conn:
        conn.execute("INSERT INTO property (id, title, object_type, currency, created_at, temperature_source, setup) "
                     "VALUES (1, 'Haus', 'Einfamilienhaus', 'EUR', '2025-01-01 00:00:00', 'dwd', ?)",
                     (json.dumps(GERMAN_SETUP),))
        conn.execute("INSERT INTO property (id, title, currency, created_at, temperature_source, setup) "
                     "VALUES (2, 'Wohnung', 'EUR', '2025-01-01 00:00:00', 'dwd', ?)",
                     (json.dumps({"heating": "gas", "pv_kwp": 3}),))  # first format: stays as it is
        conn.execute("INSERT INTO setting (key, value) VALUES ('onboarding', ?)",
                     (json.dumps({"state": "started", "step": "zaehler", "updated_at": "2025-01-01T00:00:00"}),))

    client = TestClient(create_app(f"sqlite:///{db_path}", run_scheduler=False))

    stored = _stored_setup(db_path, 1)
    assert stored == ENGLISH_SETUP
    assert _stored_setup(db_path, 2) == {"heating": "gas", "pv_kwp": 3}
    setup = client.get("/api/properties/1/setup").json()["setup"]
    assert setup["heating"][1]["type"] == "hp_air" and setup["other"][1]["carrier"] == "water"
    assert setup["household"]["profile"] == "high" and setup["pool"]["heating"] == "house_heat_pump"
    assert client.get("/api/properties/2/setup").json()["setup"]["heating"][0]["type"] == "gas_condensing"
    assert client.get("/api/onboarding").json()["step"] == "meters"
    assert client.get("/api/properties/1").json()["object_type"] == "detached"
    impact = client.get("/api/properties/1/setup/impact")
    assert impact.status_code == 200
    # a second start changes nothing
    Database(f"sqlite:///{db_path}").create_all()
    assert _stored_setup(db_path, 1) == stored


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("METERBOOK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("METERBOOK_STATIC_DIR", str(tmp_path / "no-frontend"))
    return TestClient(create_app(f"sqlite:///{tmp_path / 'test.sqlite'}", run_scheduler=False))


def test_api_accepts_old_values_and_answers_in_english(client, tmp_path):
    prop = client.post("/api/properties", json={"title": "Haus"}).json()["id"]
    meter = client.post(f"/api/properties/{prop}/meters", json={"kind": "electricity", "name": "Strom", "unit": "kWh"})
    assert meter.status_code == 201
    # an old browser tab sends the German values
    preview = client.post(f"/api/properties/{prop}/setup/preview", json=GERMAN_SETUP)
    assert preview.status_code == 200, preview.text
    r = client.put(f"/api/properties/{prop}/setup", json={"setup": GERMAN_SETUP})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["setup"]["heating"][0]["type"] == "gas_old" and body["setup"]["ev"][0]["charging_days"] == "weekends"
    assert body["options"]["heating.type"][0] == "hp_air"
    assert not any(v in L.HEATING_TYPE for v in body["options"]["heating.type"])
    stored = _stored_setup(tmp_path / "test.sqlite", prop)
    assert stored["hot_water"][0]["solar_thermal"]["orientation"] == "southwest"
    assert stored["other"][0]["carrier"] == "electricity"
    # unknown values are still refused
    bad = json.loads(json.dumps(ENGLISH_SETUP))
    bad["heating"][0]["type"] = "kohle"
    assert client.put(f"/api/properties/{prop}/setup", json={"setup": bad}).status_code == 422
    # the old step names of the setup assistant
    assert client.put("/api/onboarding", json={"state": "started", "step": "heizung"}).json()["step"] == "heating"


def test_breakdown_labels_use_english_keys():
    labels = consumer_labels(parse_setup(GERMAN_SETUP, 3, 140))
    assert set(labels) == {"household", "heating:0", "heating:1", "hp_cooling:1", "hot_water:0", "pool", "ev:0",
                           "air_conditioning", "pv", "other:0", "other:1", "rest"}
    assert labels["heating:1"].params == {"type": "hp_air"} and str(labels["heating:1"]) == "Heating: air-source heat pump"
    assert _label(labels, "submeter", "heat_pump").code == "consumer.submeter"


def test_property_type_is_stored_in_english(client):
    created = client.post("/api/properties", json={"title": "Flat", "object_type": "Wohnung"}).json()
    assert created["object_type"] == "apartment"
    custom = client.post("/api/properties", json={"title": "Barn", "object_type": "Scheune"}).json()
    assert custom["object_type"] == "Scheune"  # free text stays as entered
