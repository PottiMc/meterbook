"""The statistics cache: answers stay the same, every write makes them recompute."""

from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from meterbook import context
from meterbook.db import data_generation
from meterbook.main import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("METERBOOK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("METERBOOK_STATIC_DIR", str(tmp_path / "none"))
    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    context.clear_cache()
    return TestClient(create_app(f"sqlite:///{tmp_path / 't.sqlite'}", run_scheduler=False))


def _setup(client) -> tuple[int, int]:
    prop = client.post("/api/properties", json={"title": "Haus"}).json()["id"]
    meter = client.post(f"/api/properties/{prop}/meters", json={"kind": "electricity", "name": "Strom", "unit": "kWh"}).json()["id"]
    start = datetime(date.today().year - 1, 1, 1, 20)
    for i in range(0, 400, 10):
        at = start + timedelta(days=i)
        if at.date() >= date.today():
            break
        client.post(f"/api/meters/{meter}/readings", json={"at": at.isoformat(), "value": 1000 + i * 8, "status": "valid"})
    return prop, meter


def _year(client, meter) -> dict:
    buckets = client.get(f"/api/meters/{meter}/statistics", params={"period": "year"}).json()["buckets"]
    return buckets[-1]


def test_repeated_requests_give_the_same_answer(client):
    prop, meter = _setup(client)
    first = client.get(f"/api/meters/{meter}/statistics", params={"period": "month"}).json()
    again = client.get(f"/api/meters/{meter}/statistics", params={"period": "month"}).json()
    assert first == again
    assert client.get(f"/api/properties/{prop}/overview").json() == client.get(f"/api/properties/{prop}/overview").json()


def test_a_new_reading_is_seen_at_once(client):
    _prop, meter = _setup(client)
    before = _year(client, meter)
    last = client.get(f"/api/meters/{meter}").json()
    at = datetime.fromisoformat(last["last_reading_at"]) + timedelta(days=1)
    if at.date() >= date.today():
        pytest.skip("too early in the year")
    client.post(f"/api/meters/{meter}/readings", json={"at": at.isoformat(), "value": last["last_value"] + 500, "status": "valid"})
    after = _year(client, meter)
    assert after["consumption"] == pytest.approx(before["consumption"] + 500, abs=0.01)


def test_changing_and_deleting_a_reading_is_seen_at_once(client):
    _prop, meter = _setup(client)
    readings = client.get(f"/api/meters/{meter}/readings").json()
    newest = readings[0]
    before = _year(client, meter)["consumption"]
    client.patch(f"/api/readings/{newest['id']}", json={"value": newest["value"] + 100})
    assert _year(client, meter)["consumption"] == pytest.approx(before + 100, abs=0.01)
    client.patch(f"/api/readings/{newest['id']}", json={"status": "rejected"})
    rejected = _year(client, meter)["consumption"]
    assert rejected < before
    client.delete(f"/api/readings/{newest['id']}")
    assert _year(client, meter)["consumption"] == pytest.approx(rejected, abs=0.01)


def test_a_contract_changes_the_costs_at_once(client):
    prop, meter = _setup(client)
    assert _year(client, meter)["costs"]["total"] == 0
    client.post(f"/api/properties/{prop}/contracts", json={
        "kind": "electricity", "name": "Tarif", "start": f"{date.today().year - 1}-01-01", "unit_price_ct": 30})
    assert _year(client, meter)["costs"]["total"] > 0


def test_reads_do_not_count_as_changes(client):
    _prop, meter = _setup(client)
    _year(client, meter)
    generation = data_generation()
    _year(client, meter)
    client.get(f"/api/meters/{meter}/heatmap")
    assert data_generation() == generation


def test_a_setup_preview_leaves_the_saved_setup_alone(client):
    prop, _meter = _setup(client)
    saved = client.get(f"/api/properties/{prop}/setup/impact").json()
    setup = client.get(f"/api/properties/{prop}/setup").json()["setup"]
    client.post(f"/api/properties/{prop}/setup/preview", json=setup)
    assert client.get(f"/api/properties/{prop}/setup/impact").json() == saved
