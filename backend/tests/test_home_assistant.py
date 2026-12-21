"""Home Assistant pull/push against a simulated Home Assistant."""

import json
from datetime import datetime, time, timedelta, timezone
from urllib.parse import parse_qs, unquote

import httpx
import pytest
from fastapi.testclient import TestClient

from meterbook.ha import client as ha_client
from meterbook.ha.units import convert
from meterbook.main import create_app


class FakeHA:
    def __init__(self):
        self.token = "test-token"
        self.states = {}
        self.history = {}  # entity_id -> list of (aware datetime, state)
        self.pushed = {}

    def add(self, entity_id, state, unit, device_class=None, state_class="total_increasing", history=None):
        self.states[entity_id] = {
            "entity_id": entity_id,
            "state": state,
            "attributes": {"friendly_name": entity_id.split(".")[1], "unit_of_measurement": unit,
                           "device_class": device_class, "state_class": state_class},
        }
        self.history[entity_id] = history or []

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.headers.get("Authorization") != f"Bearer {self.token}":
            return httpx.Response(401)
        path = unquote(request.url.path)
        if path == "/api/config":
            return httpx.Response(200, json={"version": "2026.11.1", "time_zone": "Europe/Berlin", "location_name": "Test",
                                                 "language": "de"})
        if path == "/api/states" and request.method == "GET":
            return httpx.Response(200, json=list(self.states.values()))
        if path.startswith("/api/states/"):
            entity_id = path.removeprefix("/api/states/")
            if request.method == "POST":
                self.pushed[entity_id] = json.loads(request.content)
                return httpx.Response(201, json={})
            return httpx.Response(200, json=self.states[entity_id]) if entity_id in self.states else httpx.Response(404)
        if path.startswith("/api/history/period/"):
            start = datetime.fromisoformat(path.removeprefix("/api/history/period/"))
            q = parse_qs(request.url.query.decode())
            entity_id = q["filter_entity_id"][0]
            end = datetime.fromisoformat(q["end_time"][0])
            points = sorted(self.history.get(entity_id, []))
            before = [p for p in points if p[0] <= start]
            inside = [p for p in points if start < p[0] <= end]
            rows = ([before[-1]] if before else []) + inside
            attrs = self.states[entity_id]["attributes"]
            return httpx.Response(200, json=[[{"entity_id": entity_id, "state": s, "attributes": attrs,
                                               "last_changed": t.astimezone(timezone.utc).isoformat()} for t, s in rows]])
        return httpx.Response(404)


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


BERLIN = timezone(timedelta(hours=1))


def at(day: int, hour: int = 20, minute: int = 0) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=BERLIN)


def setup_water(client, ha, history, unit="L"):
    prop = client.post("/api/properties", json={"title": "Haus"}).json()["id"]
    meter = client.post(f"/api/properties/{prop}/meters", json={
        "kind": "water_cold", "name": "Wasser", "unit": "m³", "ha_entity_id": "sensor.wasser"}).json()["id"]
    for day, value in ((1, 100.0), (8, 101.4), (15, 102.8), (20, 103.8)):
        client.post(f"/api/meters/{meter}/readings", json={"at": f"2026-11-{day:02d}T20:00:00", "value": value})
    ha.add("sensor.wasser", "0", unit, device_class="water", history=history)
    client.put("/api/ha/settings", json={"url": "http://ha.local:8123", "token": ha.token})
    return prop, meter


def test_units():
    assert convert(305323.0, "L", "m³") == pytest.approx(305.323)
    assert convert(1500, "Wh", "kWh") == pytest.approx(1.5)
    assert convert(1, "MWh", "kWh") == 1000
    assert convert(5, "kWh", "m³") is None
    assert convert(5, "°C", "kWh") is None


def test_settings_never_return_the_token(client, ha):
    out = client.put("/api/ha/settings", json={"url": "http://ha.local:8123/", "token": "secret", "pull_time": "20:00"}).json()
    assert out["has_token"] and out["url"] == "http://ha.local:8123" and "secret" not in json.dumps(out)
    assert client.put("/api/ha/settings", json={"url": "ha.local"}).status_code == 422
    assert client.put("/api/ha/settings", json={"pull_time": "25:00"}).status_code == 422


def test_connection_test(client, ha):
    assert client.post("/api/ha/test").json()["ok"] is False
    client.put("/api/ha/settings", json={"url": "http://ha.local:8123", "token": "wrong"})
    assert "token" in client.post("/api/ha/test").json()["message"]
    client.put("/api/ha/settings", json={"token": ha.token})
    result = client.post("/api/ha/test").json()
    assert result["ok"] and result["time_zone"] == "Europe/Berlin"


def test_two_pulls_at_once_store_the_value_once(client, ha, monkeypatch):
    """A double click on "pull now" (or the daily job at the same moment) must not store the reading twice."""
    import threading

    prop, meter = setup_water(client, ha, [(at(21, 6), "104000"), (at(21, 19, 30), "104050")])
    both_inside = threading.Barrier(2, timeout=1)

    def handler(request):
        if request.url.path.startswith("/api/history/"):
            try:
                both_inside.wait()  # without serialisation both requests read HA before either stores
            except threading.BrokenBarrierError:
                pass
        return ha.handler(request)

    monkeypatch.setattr(ha_client, "DEFAULT_TRANSPORT", httpx.MockTransport(handler))
    before = len(client.get(f"/api/meters/{meter}/readings").json())
    threads = [threading.Thread(target=client.post, args=("/api/ha/pull",), kwargs={"json": {"day": "2026-11-21"}})
               for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    readings = client.get(f"/api/meters/{meter}/readings").json()
    assert len(readings) == before + 1


def test_water_sensors_are_offered(client, ha):
    ha.add("sensor.wasser", "1", "m³", device_class="water")
    ha.add("sensor.temperatur", "3", "°C", device_class="temperature", state_class="measurement")
    client.put("/api/ha/settings", json={"url": "http://ha.local:8123", "token": ha.token})
    ids = [e["entity_id"] for e in client.get("/api/ha/entities").json()]
    assert ids == ["sensor.wasser"]
    assert len(client.get("/api/ha/entities", params={"all": True}).json()) == 2


def test_pull_converts_litres_and_is_idempotent(client, ha):
    prop, meter = setup_water(client, ha, [(at(21, 6), "104000"), (at(21, 19, 30), "104050"), (at(21, 21), "104200")])
    result = client.post("/api/ha/pull", json={"day": "2026-11-21"}).json()
    assert result[0]["status"] == "ok" and result[0]["value"] == pytest.approx(104.05)  # value at 20:00, not 21:00
    readings = client.get(f"/api/meters/{meter}/readings").json()
    newest = readings[0]
    assert newest["at"] == "2026-11-21T20:00:00" and newest["source"] == "home_assistant"
    assert newest["status"] == "valid"
    again = client.post("/api/ha/pull", json={"day": "2026-11-21"}).json()
    assert again[0]["status"] == "skipped"
    assert len(client.get(f"/api/meters/{meter}/readings").json()) == len(readings)
    # meter settings stay as they are
    assert client.get(f"/api/meters/{meter}").json()["unit"] == "m³"


def test_unit_mix_up_goes_to_review(client, ha):
    # sensor reports m³ but someone configured it as litres: value 1000× too high
    prop, meter = setup_water(client, ha, [(at(21, 19), "104050")], unit="m³")
    result = client.post("/api/ha/pull", json={"day": "2026-11-21"}).json()[0]
    assert result["status"] == "review" and "unusually high" in result["message"]
    review = client.get(f"/api/ha/review/{prop}").json()
    assert review[0]["value"] == pytest.approx(104050) and review[0]["previous_value"] == pytest.approx(103.8)
    # reviewed values do not count in statistics until confirmed
    stats = client.get(f"/api/meters/{meter}/statistics", params={"period": "custom", "start": "2026-11-01",
                                                                  "end": "2026-11-30"}).json()
    assert stats["buckets"][0]["consumption"] == pytest.approx(3.8)


def test_falling_value_and_invalid_states(client, ha):
    prop, meter = setup_water(client, ha, [(at(21, 19), "90000"), (at(22, 19), "unavailable")])
    assert client.post("/api/ha/pull", json={"day": "2026-11-21"}).json()[0]["status"] == "review"
    bad = client.post("/api/ha/pull", json={"day": "2026-11-22"}).json()[0]
    assert bad["status"] == "error" and "unavailable" in bad["message"]
    log = client.get("/api/ha/log").json()
    assert {row["status"] for row in log} == {"review", "error"}


def test_incompatible_unit_is_rejected(client, ha):
    prop, meter = setup_water(client, ha, [(at(21, 19), "5")], unit="kWh")
    result = client.post("/api/ha/pull", json={"day": "2026-11-21"}).json()[0]
    assert result["status"] == "error" and "Unit" in result["message"]


def test_catch_up_pulls_missed_days(client, ha):
    from meterbook.ha import sync

    history = [(at(d, 19), str(103800 + (d - 20) * 200)) for d in range(21, 26)]
    prop, meter = setup_water(client, ha, history)
    with client.app.state.db.sessionmaker() as session:
        results = sync.pull_all(session, ha_client.HAClient("http://ha.local:8123", ha.token), time(20, 0),
                                now=at(25, 21))
    assert [r.target.day for r in results] == [20, 21, 22, 23, 24, 25]
    assert results[0].status == "skipped"  # manual reading at 20:00 on the 20th exists
    assert all(r.status == "ok" for r in results[1:])


def test_pull_now_before_pull_time_fetches_the_current_value(client, ha):
    """'Jetzt abrufen' at 14:30 must not answer 'nothing due' – it fetches today's current value."""
    from meterbook.ha import sync

    history = [(at(21, 19), "104000"), (at(22, 14), "104050")]
    prop, meter = setup_water(client, ha, history)
    hc = ha_client.HAClient("http://ha.local:8123", ha.token)
    with client.app.state.db.sessionmaker() as session:
        results = sync.pull_now(session, hc, time(20, 0), now=at(22, 14, 30))
    assert [(r.target.day, r.target.hour, r.status) for r in results] == [(20, 20, "skipped"), (21, 20, "ok"), (22, 14, "ok")]
    assert results[-1].value == pytest.approx(104.05)

    # the interim value does not replace the daily value: the job at 20:00 still fetches it
    ha.history["sensor.wasser"].append((at(22, 19, 50), "104100"))
    with client.app.state.db.sessionmaker() as session:
        daily = sync.pull_all(session, hc, time(20, 0), now=at(22, 20, 5))
    assert [(r.target.day, r.target.hour, r.status) for r in daily] == [(22, 20, "ok")]
    assert daily[0].value == pytest.approx(104.1)

    # pressed again after the daily pull: one line per meter, nothing new
    with client.app.state.db.sessionmaker() as session:
        again = sync.pull_now(session, hc, time(20, 0), now=at(22, 21))
    assert [(r.status, r.message.code) for r in again] == [("skipped", "already_pulled")]


def test_push_publishes_sensors(client, ha):
    prop, meter = setup_water(client, ha, [(at(21, 19), "104050")])
    client.post(f"/api/properties/{prop}/contracts", json={
        "kind": "water_cold", "name": "Wasserwerk", "start": "2026-01-01", "unit_price_ct": 500, "advance_amount": 30})
    out = client.post("/api/ha/push").json()
    assert out["errors"] == []
    base = f"sensor.meterbook_wasser_{meter}"
    assert ha.pushed[f"{base}_reading"]["state"] == pytest.approx(103.8)
    assert ha.pushed[f"{base}_reading"]["attributes"]["device_class"] == "water"
    assert ha.pushed[f"{base}_costs_year"]["attributes"]["unit_of_measurement"] == "EUR"
    assert f"{base}_advance_balance" in ha.pushed
    assert ha.pushed["sensor.meterbook_haus_review"]["state"] == 0


def test_beta_instance_pushes_its_own_sensors(client, ha, monkeypatch):
    """The beta add-on (METERBOOK_INSTANCE=beta) does not overwrite the stable add-on's sensors."""
    monkeypatch.setenv("METERBOOK_INSTANCE", "beta")
    prop, meter = setup_water(client, ha, [(at(21, 19), "104050")])
    out = client.post("/api/ha/push").json()
    assert out["errors"] == []
    assert f"sensor.meterbook_beta_wasser_{meter}_reading" in ha.pushed
    assert ha.pushed["sensor.meterbook_beta_haus_review"]["attributes"]["attribution"] == "Meterbook Beta"
    assert not any(e.startswith("sensor.meterbook_wasser") for e in ha.pushed)


def test_temperature_sensors_can_be_listed(client, ha):
    ha.add("sensor.aussen", "-0.4", "°C", device_class="temperature", state_class="measurement")
    ha.add("sensor.wasser", "1", "m³", device_class="water")
    client.put("/api/ha/settings", json={"url": "http://ha.local:8123", "token": ha.token})
    ids = [e["entity_id"] for e in client.get("/api/ha/entities", params={"device_class": "temperature"}).json()]
    assert ids == ["sensor.aussen"]
