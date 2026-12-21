from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from meterbook.importers import csv_import
from meterbook.main import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("METERBOOK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("METERBOOK_STATIC_DIR", str(tmp_path / "none"))
    return TestClient(create_app(f"sqlite:///{tmp_path / 't.sqlite'}", run_scheduler=False))


def test_parse_numbers_and_dates():
    assert csv_import.parse_number("12.345,6") == 12345.6
    assert csv_import.parse_number("12,345.6") == 12345.6
    assert csv_import.parse_number("345,25") == 345.25
    assert csv_import.parse_time("01.02.26 08:30") == datetime(2026, 2, 1, 8, 30)
    assert csv_import.parse_time("2026-02-01T08:30:00Z") == datetime(2026, 2, 1, 8, 30)
    with pytest.raises(ValueError):
        csv_import.parse_time("Februar")


def test_template_parses_itself():
    result = csv_import.parse(csv_import.template_csv())
    assert result.errors == [] and result.has_header
    assert result.meters[0].readings[0].value == 12345.6
    assert {m.name: (m.kind, m.unit, len(m.readings)) for m in result.meters} == {
        "Electricity meter": ("electricity", "kWh", 2), "Water meter": ("water_cold", "m³", 2)}
    # the German template (German headers and kind names) is read the same way
    result = csv_import.parse(csv_import.template_csv("de"))
    assert result.errors == [] and result.has_header
    assert result.meters[0].readings[0].value == 12345.6
    assert {m.name: (m.kind, m.unit, len(m.readings)) for m in result.meters} == {
        "Stromzähler": ("electricity", "kWh", 2), "Wasserzähler": ("water_cold", "m³", 2)}


def test_two_column_file_needs_target():
    raw = b"2026-01-01T00:00:00,100\n2026-02-01T00:00:00,150\n"
    assert csv_import.parse(raw).errors
    result = csv_import.parse(raw, default_meter="Strom")
    assert len(result.meters[0].readings) == 2 and result.meters[0].readings[1].value == 150


def test_csv_import_flow(client):
    template = client.get("/api/import/csv/template")
    assert template.headers["content-disposition"].endswith('meterbook-template.csv"')
    assert template.content.decode("utf-8-sig").startswith("meter;kind;unit;timestamp;value;comment")
    german = client.get("/api/import/csv/template?lang=de")
    assert german.headers["content-disposition"].endswith('meterbook-template.de.csv"')
    assert german.content.decode("utf-8-sig").startswith("zaehler;art;einheit;zeitpunkt;stand;kommentar")
    assert client.get("/api/import/csv/vorlage").content == german.content  # old path of the German template
    prop = client.post("/api/properties", json={"title": "Haus"}).json()["id"]
    electricity = client.post(f"/api/properties/{prop}/meters", json={"kind": "electricity", "name": "Stromzähler", "unit": "kWh"}).json()
    client.post(f"/api/meters/{electricity['id']}/readings", json={"at": "2026-01-01T08:00:00", "value": 12345.6})
    pre = client.post("/api/import/csv/preview", data={"property_id": prop},
                      files={"file": ("v.csv", csv_import.template_csv("de"), "text/csv")}).json()
    by_name = {m["name"]: m for m in pre["meters"]}
    assert by_name["Stromzähler"]["action"] == "add" and by_name["Stromzähler"]["duplicates"] == 1
    assert by_name["Wasserzähler"]["action"] == "create"
    done = client.post("/api/import/csv/commit", json={"token": pre["token"], "property_id": prop}).json()
    assert done == {"property_id": prop, "created_meters": 1, "readings": 3, "skipped": 1}


def test_consumption_column_is_summed(client):
    prop = client.post("/api/properties", json={"title": "Haus"}).json()["id"]
    m = client.post(f"/api/properties/{prop}/meters", json={"kind": "water_cold", "name": "Wasser", "unit": "m³"}).json()
    client.post(f"/api/meters/{m['id']}/readings", json={"at": "2026-01-01T00:00:00", "value": 100})
    raw = "zeitpunkt;verbrauch\n02.01.2026;1,5\n03.01.2026;2\n".encode()
    pre = client.post("/api/import/csv/preview", data={"property_id": prop, "meter_id": m["id"]},
                      files={"file": ("v.csv", raw, "text/csv")}).json()
    assert pre["meters"][0]["consumption_mode"]
    client.post("/api/import/csv/commit", json={"token": pre["token"], "property_id": prop, "meter_id": m["id"]})
    values = [r["value"] for r in client.get(f"/api/meters/{m['id']}/readings").json()]
    assert values == [103.5, 101.5, 100]


def test_new_meter_without_kind_is_an_error(client):
    prop = client.post("/api/properties", json={"title": "Haus"}).json()["id"]
    raw = "zaehler;zeitpunkt;stand\nGarage;01.01.2026;5\n".encode()
    pre = client.post("/api/import/csv/preview", data={"property_id": prop}, files={"file": ("v.csv", raw, "text/csv")}).json()
    assert pre["meters"][0]["action"] == "error"
    assert client.post("/api/import/csv/commit", json={"token": pre["token"], "property_id": prop}).status_code == 422


def test_headerless_semicolon_with_decimal_comma():
    raw = "01.11.2026 20:00;540,1\n02.11.2026 20:00;541,7\n".encode()
    result = csv_import.parse(raw, default_meter="Strom")
    assert result.errors == [] and [r.value for r in result.meters[0].readings] == [540.1, 541.7]


def test_meter_without_valid_rows_is_skipped(client):
    prop = client.post("/api/properties", json={"title": "Haus"}).json()["id"]
    raw = "zaehler;art;zeitpunkt;stand\nGarage;Strom;kaputt;5\n".encode()
    pre = client.post("/api/import/csv/preview", data={"property_id": prop}, files={"file": ("v.csv", raw, "text/csv")}).json()
    assert pre["meters"][0]["action"] == "skip"
    done = client.post("/api/import/csv/commit", json={"token": pre["token"], "property_id": prop}).json()
    assert done["created_meters"] == 0


def test_new_heat_meter_in_mwh_gets_kwh_factor(client):
    prop = client.post("/api/properties", json={"title": "Haus"}).json()["id"]
    raw = "zaehler;art;einheit;zeitpunkt;stand\nWärme;heat;MWh;01.01.2026;10,5\nWärme;heat;MWh;01.02.2026;11,7\n".encode()
    pre = client.post("/api/import/csv/preview", data={"property_id": prop},
                      files={"file": ("v.csv", raw, "text/csv")}).json()
    client.post("/api/import/csv/commit", json={"token": pre["token"], "property_id": prop})
    heat = next(m for m in client.get(f"/api/properties/{prop}/meters").json() if m["name"] == "Wärme")
    assert heat["unit"] == "MWh" and heat["energy_factor"] == 1000
