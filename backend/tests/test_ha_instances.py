"""Several Home Assistant instances: each property can use its own (e.g. a second house)."""

import httpx
import pytest
from fastapi.testclient import TestClient

from meterbook.ha import client as ha_client
from meterbook.ha import scheduler
from meterbook.main import create_app

from test_home_assistant import FakeHA, at


@pytest.fixture
def instances(monkeypatch):
    """Two simulated instances, told apart by host and token."""
    home, holiday = FakeHA(), FakeHA()
    holiday.token = "other-token"
    by_host = {"ha.local": home, "ferien.local": holiday}
    monkeypatch.setattr(ha_client, "DEFAULT_TRANSPORT", httpx.MockTransport(lambda r: by_host[r.url.host].handler(r)))
    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    return home, holiday


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("METERBOOK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("METERBOOK_STATIC_DIR", str(tmp_path / "none"))
    return TestClient(create_app(f"sqlite:///{tmp_path / 't.sqlite'}", run_scheduler=False))


def water_meter(client, title, entity):
    prop = client.post("/api/properties", json={"title": title}).json()["id"]
    meter = client.post(f"/api/properties/{prop}/meters", json={
        "kind": "water_cold", "name": "Wasser", "unit": "m³", "ha_entity_id": entity}).json()["id"]
    client.post(f"/api/meters/{meter}/readings", json={"at": "2026-11-20T20:00:00", "value": 100.0})
    return prop, meter


def test_new_property_uses_the_installation_wide_connection(client, instances):
    home, _ = instances
    client.put("/api/ha/settings", json={"url": "http://ha.local:8123", "token": home.token})
    prop = client.post("/api/properties", json={"title": "Haus"}).json()["id"]
    body = client.get(f"/api/ha/properties/{prop}/connection").json()
    assert body == {"property_id": prop, "mode": "default", "url": "", "has_token": False,
                    "effective": "token", "default_mode": "token"}


def test_own_instance_is_stored_without_returning_the_token(client, instances):
    _, holiday = instances
    prop = client.post("/api/properties", json={"title": "Ferienhaus"}).json()["id"]
    r = client.put(f"/api/ha/properties/{prop}/connection",
                   json={"mode": "own", "url": "http://ferien.local:8123/", "token": holiday.token})
    assert r.status_code == 200
    body = r.json()
    assert body["mode"] == "own" and body["effective"] == "own" and body["has_token"] is True
    assert body["url"] == "http://ferien.local:8123"
    assert holiday.token not in r.text
    assert client.post("/api/ha/test", params={"property_id": prop}).json()["ok"] is True
    # the installation-wide connection is still unset
    assert client.post("/api/ha/test").json()["ok"] is False


def test_own_instance_needs_an_address(client, instances):
    prop = client.post("/api/properties", json={"title": "Ferienhaus"}).json()["id"]
    assert client.put(f"/api/ha/properties/{prop}/connection", json={"mode": "own"}).status_code == 422
    assert client.put(f"/api/ha/properties/{prop}/connection", json={"mode": "own", "url": "ferien"}).status_code == 422


def test_each_property_pulls_and_pushes_to_its_own_instance(client, instances):
    home, holiday = instances
    client.put("/api/ha/settings", json={"url": "http://ha.local:8123", "token": home.token, "push_enabled": True})
    p1, m1 = water_meter(client, "Haus", "sensor.wasser")
    p2, m2 = water_meter(client, "Ferienhaus", "sensor.wasser")  # same entity id, different instance
    client.put(f"/api/ha/properties/{p2}/connection",
               json={"mode": "own", "url": "http://ferien.local:8123", "token": holiday.token})
    home.add("sensor.wasser", "101.5", "m³", device_class="water", history=[(at(21, 19), "101.5")])
    holiday.add("sensor.wasser", "100.25", "m³", device_class="water", history=[(at(21, 19), "100.25")])

    summary = scheduler.run_once(client.app.state.db, now=at(21, 21))
    assert summary["connected"] is True and summary["errors"] == []
    values = {r["meter_id"]: r["value"] for r in summary["pulled"]}
    assert values == {m1: pytest.approx(101.5), m2: pytest.approx(100.25)}

    # sensors of each house end up in its own Home Assistant
    assert "sensor.meterbook_haus_review" in home.pushed
    assert "sensor.meterbook_haus_review" not in holiday.pushed
    assert "sensor.meterbook_ferienhaus_review" in holiday.pushed
    assert "sensor.meterbook_ferienhaus_review" not in home.pushed


def test_sensor_list_comes_from_the_property_instance(client, instances):
    home, holiday = instances
    client.put("/api/ha/settings", json={"url": "http://ha.local:8123", "token": home.token})
    home.add("sensor.strom_haus", "1", "kWh", device_class="energy")
    holiday.add("sensor.strom_ferien", "1", "kWh", device_class="energy")
    p1 = client.post("/api/properties", json={"title": "Haus"}).json()["id"]
    p2 = client.post("/api/properties", json={"title": "Ferienhaus"}).json()["id"]
    client.put(f"/api/ha/properties/{p2}/connection",
               json={"mode": "own", "url": "http://ferien.local:8123", "token": holiday.token})
    ids = lambda p: [e["entity_id"] for e in client.get("/api/ha/entities", params={"property_id": p}).json()]
    assert ids(p1) == ["sensor.strom_haus"]
    assert ids(p2) == ["sensor.strom_ferien"]


def test_property_without_home_assistant_is_left_out(client, instances):
    home, _ = instances
    client.put("/api/ha/settings", json={"url": "http://ha.local:8123", "token": home.token, "push_enabled": True})
    p1, m1 = water_meter(client, "Haus", "sensor.wasser")
    p2, m2 = water_meter(client, "Wohnung", "sensor.wasser")
    client.put(f"/api/ha/properties/{p2}/connection", json={"mode": "none"})
    home.add("sensor.wasser", "101.5", "m³", device_class="water", history=[(at(21, 19), "101.5")])

    summary = scheduler.run_once(client.app.state.db, now=at(21, 21))
    assert [r["meter_id"] for r in summary["pulled"]] == [m1]
    assert "sensor.meterbook_wohnung_review" not in home.pushed
    assert client.get(f"/api/ha/properties/{p2}/connection").json()["effective"] == "none"
    assert client.get("/api/ha/entities", params={"property_id": p2}).status_code == 409


def test_addon_is_the_default_without_any_token(client, instances, monkeypatch):
    monkeypatch.setenv("SUPERVISOR_TOKEN", "supervisor")
    prop = client.post("/api/properties", json={"title": "Haus"}).json()["id"]
    body = client.get(f"/api/ha/properties/{prop}/connection").json()
    assert body["default_mode"] == "addon" and body["effective"] == "addon"


def test_an_address_that_is_not_home_assistant_is_reported_not_crashed(client, monkeypatch):
    """A web page (login page of a proxy, another app) answers 200 with HTML instead of JSON."""
    page = httpx.MockTransport(lambda r: httpx.Response(200, text="<html>Sign in</html>",
                                                        headers={"content-type": "text/html"}))
    monkeypatch.setattr(ha_client, "DEFAULT_TRANSPORT", page)
    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    client.put("/api/ha/settings", json={"url": "http://proxy.local", "token": "t"})
    r = client.post("/api/ha/test")
    assert r.status_code == 200
    assert r.json()["ok"] is False and r.json()["message_code"] == "ha.unreachable"
    assert client.get("/api/ha/entities").status_code == 502


def test_one_broken_instance_does_not_stop_the_others(client, instances, monkeypatch):
    home, holiday = instances
    by_host = {"ha.local": home.handler,
               "ferien.local": lambda r: httpx.Response(200, text="<html>maintenance</html>")}
    monkeypatch.setattr(ha_client, "DEFAULT_TRANSPORT", httpx.MockTransport(lambda r: by_host[r.url.host](r)))
    client.put("/api/ha/settings", json={"url": "http://ha.local:8123", "token": home.token})
    p2, m2 = water_meter(client, "Ferienhaus", "sensor.wasser")  # created first: its instance comes first
    p1, m1 = water_meter(client, "Haus", "sensor.wasser")
    client.put(f"/api/ha/properties/{p2}/connection",
               json={"mode": "own", "url": "http://ferien.local:8123", "token": holiday.token})
    home.add("sensor.wasser", "101.5", "m³", device_class="water", history=[(at(21, 19), "101.5")])

    summary = scheduler.run_once(client.app.state.db, now=at(21, 21))
    results = {r["meter_id"]: r for r in summary["pulled"]}
    assert results[m1]["value"] == pytest.approx(101.5)
    assert results.get(m2, {}).get("value") is None
