"""Back-fill of readings from the long-term statistics of Home Assistant."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient

from meterbook.ha import client as ha_client
from meterbook.main import create_app

from test_home_assistant import FakeHA

BERLIN = ZoneInfo("Europe/Berlin")


class FakeStatistics:
    """``recorder/get_statistics_metadata`` and ``recorder/statistics_during_period`` of one sensor."""

    def __init__(self):
        self.unit = "kWh"
        self.has_sum = True
        self.known = True
        self.days: dict[date, float | None] = {}  # day -> meter reading at its end
        self.requests: list[dict] = []

    def reply(self, command):
        self.requests.append(command)
        if command["type"] == "recorder/get_statistics_metadata":
            meta = [{"statistic_id": command["statistic_ids"][0], "has_sum": self.has_sum,
                     "statistics_unit_of_measurement": self.unit}] if self.known else []
            return {"type": "result", "success": True, "result": meta}
        assert command["type"] == "recorder/statistics_during_period"
        assert command["period"] == "day" and command["types"] == ["state"]
        start = datetime.fromisoformat(command["start_time"])
        end = datetime.fromisoformat(command["end_time"])
        rows = []
        for day, state in sorted(self.days.items()):
            begin = datetime.combine(day, time.min, BERLIN)
            if start <= begin < end:
                stop = datetime.combine(day + timedelta(days=1), time.min, BERLIN)
                rows.append({"start": begin.timestamp() * 1000, "end": stop.timestamp() * 1000, "state": state})
        return {"type": "result", "success": True, "result": {command["statistic_ids"][0]: rows}}


@pytest.fixture
def stats(monkeypatch):
    fake = FakeHA()
    monkeypatch.setattr(ha_client, "DEFAULT_TRANSPORT", httpx.MockTransport(fake.handler))
    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    statistics = FakeStatistics()
    monkeypatch.setattr(ha_client.HAClient, "ws_commands",
                        lambda self, commands, timeout=60: [statistics.reply(c) for c in commands])
    statistics.ha = fake
    return statistics


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("METERBOOK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("METERBOOK_STATIC_DIR", str(tmp_path / "none"))
    return TestClient(create_app(f"sqlite:///{tmp_path / 't.sqlite'}", run_scheduler=False))


def today() -> date:
    return datetime.now(BERLIN).date()


def setup(client, stats, unit="kWh"):
    prop = client.post("/api/properties", json={"title": "Haus"}).json()["id"]
    meter = client.post(f"/api/properties/{prop}/meters", json={
        "kind": "electricity", "name": "Strom", "unit": unit, "ha_entity_id": "sensor.strom"}).json()["id"]
    stats.ha.add("sensor.strom", "0", "kWh", device_class="energy")
    client.put("/api/ha/settings", json={"url": "http://ha.local:8123", "token": stats.ha.token,
                                         "timezone": "Europe/Berlin"})
    return prop, meter


def fill(stats, days: int, start: float = 1000.0, per_day: float = 10.0):
    first = today() - timedelta(days=days)
    for n in range(days + 1):  # including today: the running day must not be imported
        stats.days[first + timedelta(days=n)] = start + n * per_day


def readings(client, meter):
    return sorted(client.get(f"/api/meters/{meter}/readings").json(), key=lambda r: r["at"])


def test_preview_and_import_years_of_daily_values(client, stats):
    _, meter = setup(client, stats)
    fill(stats, 800)
    preview = client.post("/api/ha/history/preview", json={"meter_id": meter})
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["found"] == 800 and body["new_readings"] == 800 and body["review"] == 0
    assert body["duplicates"] == 0 and body["statistic_unit"] == "kWh" and body["entity_id"] == "sensor.strom"
    first_day = today() - timedelta(days=800)
    assert body["first"]["at"] == f"{first_day + timedelta(days=1)}T00:00:00"  # the reading at the end of the day
    assert body["first"]["value"] == 1000.0
    assert body["last"]["at"] == f"{today()}T00:00:00" and body["last"]["value"] == 1000.0 + 799 * 10
    assert readings(client, meter) == []  # the preview writes nothing

    done = client.post("/api/ha/history/import", json={"token": body["token"]})
    assert done.status_code == 200, done.text
    assert done.json() == {"meter_id": meter, "readings": 800, "review": 0, "skipped": 0}
    rows = readings(client, meter)
    assert len(rows) == 800 and {r["source"] for r in rows} == {"home_assistant"}
    assert {r["status"] for r in rows} == {"valid"}
    assert rows[0]["comment"].startswith("Home Assistant statistics sensor.strom: 1000 kWh")

    # a double click does not import twice; a new preview finds everything there
    assert client.post("/api/ha/history/import", json={"token": body["token"]}).status_code == 409
    again = client.post("/api/ha/history/preview", json={"meter_id": meter}).json()
    assert again["new_readings"] == 0 and again["duplicates"] == 800


def test_existing_readings_are_kept_and_the_range_can_be_limited(client, stats):
    _, meter = setup(client, stats)
    fill(stats, 30)
    pulled = today() - timedelta(days=5)
    client.post(f"/api/meters/{meter}/readings", json={"at": f"{pulled}T20:00:00", "value": 1255.0})
    body = client.post("/api/ha/history/preview", json={"meter_id": meter}).json()
    assert body["found"] == 30 and body["duplicates"] == 1 and body["new_readings"] == 29

    start = today() - timedelta(days=10)
    end = today() - timedelta(days=8)
    body = client.post("/api/ha/history/preview", json={"meter_id": meter, "start": str(start), "end": str(end)}).json()
    assert body["new_readings"] == 3
    assert body["first"]["at"] == f"{start + timedelta(days=1)}T00:00:00"
    assert body["last"]["at"] == f"{end + timedelta(days=1)}T00:00:00"


def test_units_are_converted_or_refused(client, stats):
    _, meter = setup(client, stats)
    fill(stats, 3, start=2_000_000.0, per_day=5000.0)
    stats.unit = "Wh"
    body = client.post("/api/ha/history/preview", json={"meter_id": meter}).json()
    assert body["first"]["value"] == 2000.0 and body["last"]["value"] == 2010.0

    stats.unit = "m³"
    r = client.post("/api/ha/history/preview", json={"meter_id": meter})
    assert r.status_code == 422 and r.json()["detail_code"] == "unit_mismatch"


def test_a_reset_goes_to_the_review_list_once(client, stats):
    _, meter = setup(client, stats)
    fill(stats, 40, start=5000.0)
    reset = today() - timedelta(days=10)
    for n in range(11):  # a new meter starts at 0 and keeps counting
        stats.days[reset + timedelta(days=n)] = 3.0 + n * 10
    body = client.post("/api/ha/history/preview", json={"meter_id": meter}).json()
    assert body["review"] == 1
    assert body["flagged"][0]["at"] == f"{reset + timedelta(days=1)}T00:00:00"
    assert body["flagged"][0]["reason_codes"][0]["code"] == "value_dropped"
    done = client.post("/api/ha/history/import", json={"token": body["token"]}).json()
    assert done["review"] == 1 and done["readings"] == 40
    review = client.get(f"/api/ha/review/{client.get(f'/api/meters/{meter}').json()['property_id']}").json()
    assert len(review) == 1


def test_a_spike_is_flagged_and_does_not_shift_the_baseline(client, stats):
    _, meter = setup(client, stats)
    fill(stats, 40)
    spike = today() - timedelta(days=10)
    stats.days[spike] = stats.days[spike] + 5000
    body = client.post("/api/ha/history/preview", json={"meter_id": meter}).json()
    assert [f["reason_codes"][0]["code"] for f in body["flagged"]] == ["consumption_high"]


def test_gaps_and_refusals(client, stats):
    _, meter = setup(client, stats)
    fill(stats, 5)
    stats.days[today() - timedelta(days=3)] = None
    body = client.post("/api/ha/history/preview", json={"meter_id": meter}).json()
    assert body["empty"] == 1 and body["new_readings"] == 4

    stats.has_sum = False
    r = client.post("/api/ha/history/preview", json={"meter_id": meter})
    assert r.status_code == 422 and r.json()["detail_code"] == "ha_history.not_cumulative"
    stats.known = False
    r = client.post("/api/ha/history/preview", json={"meter_id": meter})
    assert r.status_code == 422 and r.json()["detail_code"] == "ha_history.no_statistics"

    r = client.post("/api/ha/history/preview", json={"meter_id": meter, "start": str(today())})
    assert r.status_code == 422 and r.json()["detail_code"] == "ha_history.empty_range"
    r = client.post("/api/ha/history/preview", json={"meter_id": meter, "period": "year"})
    assert r.status_code == 422
    r = client.post("/api/ha/history/preview", json={"meter_id": meter, "start": "0202-01-01"})
    assert r.status_code == 422 and r.json()["detail_code"] == "error.date_out_of_range"

    prop = client.get(f"/api/meters/{meter}").json()["property_id"]
    plain = client.post(f"/api/properties/{prop}/meters", json={"kind": "electricity", "name": "B", "unit": "kWh"}).json()
    r = client.post("/api/ha/history/preview", json={"meter_id": plain["id"]})
    assert r.status_code == 422 and r.json()["detail_code"] == "ha_history.no_sensor"
    assert client.post("/api/ha/history/import", json={"token": "x"}).status_code == 400
    assert client.post("/api/ha/history/import", json={"token": "0" * 32}).status_code == 404
