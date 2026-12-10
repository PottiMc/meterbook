"""Real consumption of "Other consumers" from Home Assistant sensors."""

from datetime import date, datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from meterbook.domain.consumers import MeasuredSeries, Wx, day_features, parse_setup
from meterbook.domain.household_model import calibrate
from meterbook.ha import client as ha_client
from meterbook.main import create_app

from test_home_assistant import FakeHA

WX = Wx(10.0, 5.0, 15.0, 2.0, 4.0)
SAUNA = {"name": "Sauna", "kwh_year": 600, "season": "winter", "carrier": "electricity", "ha_entity": "sensor.sauna_energy"}


def household(values: dict[date, float] | None = None, other: dict | None = None):
    hh = parse_setup({"version": 2, "household": {}, "other": [other or SAUNA]}, 2, 120)
    if values is not None:
        hh.set_measured({"sensor.sauna_energy": values})
    return hh


def test_measured_days_replace_the_estimate_and_fill_the_rest_by_month():
    jan = {date(2026, 1, d): 3.0 for d in range(1, 15)}
    jul = {date(2025, 7, d): 0.5 for d in range(1, 15)}  # season "winter", but the sensor says otherwise
    hh = household(jan | jul)
    feats = lambda d: day_features(hh, d, WX)["main"]["other:0"]  # noqa: E731
    assert feats(date(2026, 1, 3)) == 3.0
    assert feats(date(2027, 1, 20)) == pytest.approx(3.0)  # forecast: mean of January
    assert feats(date(2026, 7, 20)) == pytest.approx(0.5)  # July from the measured July
    assert feats(date(2026, 3, 1)) == pytest.approx(1.75)  # months without data: mean of the last year
    assert hh.measured_keys() == {"other:0"}


def test_few_measured_days_keep_the_estimate_for_other_days():
    hh = household({date(2026, 1, 1): 9.0, date(2026, 1, 2): 9.0})
    assert day_features(hh, date(2026, 1, 1), WX)["main"]["other:0"] == 9.0
    assert day_features(hh, date(2026, 1, 5), WX)["main"]["other:0"] == pytest.approx(600 / 182)
    assert hh.measured_keys() == set()
    assert not MeasuredSeries({}).complete


def test_water_consumer_goes_to_the_water_meter():
    other = SAUNA | {"carrier": "water"}
    hh = household({date(2026, 1, d): 0.2 for d in range(1, 20)}, other)
    roles = day_features(hh, date(2026, 1, 5), WX)
    assert roles["water"]["other:0"] == 0.2 and "other:0" not in roles["main"]


def test_calibration_keeps_measured_consumers_at_factor_one():
    days = [date(2025, 1, 1) + timedelta(days=i) for i in range(120)]
    hh = household({d: 4.0 for d in days})
    features = {d: day_features(hh, d, WX)["main"] for d in days}
    actual = {d: 0.5 * features[d]["household"] + 4.0 for d in days}  # thriftier household, sauna as measured
    cal = calibrate(actual, features, measured=hh.measured_keys())
    assert cal.factors["other:0"] == 1.0
    assert cal.factors["household"] < 0.8


def test_wallbox_sensor_replaces_the_ev_estimate():
    ev = {"km_year": 30000, "home_share": 0.2, "ha_entity": "sensor.wallbox_energy"}
    hh = parse_setup({"version": 2, "household": {}, "ev": [ev]}, 2, 120)
    estimate = day_features(hh, date(2026, 1, 3), WX)["main"]["ev:0"]
    hh.set_measured({"sensor.wallbox_energy": {date(2026, 1, d): 7.0 for d in range(1, 15)}})
    assert day_features(hh, date(2026, 1, 3), WX)["main"]["ev:0"] == 7.0 != estimate
    assert day_features(hh, date(2027, 1, 20), WX)["main"]["ev:0"] == pytest.approx(7.0)
    assert hh.measured_keys() == {"ev:0"}


# --- API ------------------------------------------------------------------------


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


def test_refresh_stores_daily_consumption_in_kwh(client, ha, monkeypatch):
    calls = []

    def statistics(self, statistic_id, start, end, types=("mean", "min", "max")):
        calls.append((statistic_id, types))
        today = datetime.now(timezone.utc).date()
        rows = []
        for back in range(10, -1, -1):
            day = today - timedelta(days=back)
            midnight = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)  # time zone set to UTC below
            rows.append({"start": int(midnight.timestamp() * 1000), "change": 1500.0 if back else 700.0})
        rows.append({"start": rows[0]["start"] - 86_400_000, "change": -5000.0})  # counter reset: ignored
        return rows

    monkeypatch.setattr(ha_client.HAClient, "statistics_daily", statistics)
    ha.add("sensor.sauna_energy", "123456", "Wh", device_class="energy")
    client.put("/api/ha/settings", json={"url": "http://ha.local:8123", "token": ha.token, "timezone": "UTC"})
    prop = client.post("/api/properties", json={"title": "Haus"}).json()["id"]
    setup = client.get(f"/api/properties/{prop}/setup").json()["setup"]
    setup["other"] = [SAUNA]
    saved = client.put(f"/api/properties/{prop}/setup", json={"setup": setup}).json()
    assert saved["setup"]["other"][0]["ha_entity"] == "sensor.sauna_energy"
    assert saved["consumer_sensors"] == [{"entity_id": "sensor.sauna_energy", "unit": "kWh", "days": 0, "first": None,
                                          "last": None, "last_365": None, "per_day": None}]

    out = client.post(f"/api/properties/{prop}/consumer-sensors/refresh").json()
    assert calls == [("sensor.sauna_energy", ("change",))]
    assert out["message_code"] == "consumer_sensor.updated"
    sensor = out["sensors"][0]
    assert out["days"] == 10 and sensor["days"] == 10  # today is incomplete and not stored
    assert sensor["per_day"] == pytest.approx(1.5)
    # the details are computed from the measurements instead of the user's estimate
    other = out["setup"]["setup"]["other"][0]
    assert other["kwh_year"] == pytest.approx(547.5) and other["season"] == "all_year"
    assert other["watt"] is None and other["ha_entity"] == "sensor.sauna_energy"
    again = client.get(f"/api/properties/{prop}/setup").json()["setup"]["other"][0]
    assert again["kwh_year"] == pytest.approx(547.5)


def test_refresh_rejects_units_that_do_not_fit(client, ha, monkeypatch):
    monkeypatch.setattr(ha_client.HAClient, "statistics_daily", lambda *a, **k: [])
    ha.add("sensor.sauna_energy", "5", "W", device_class="power", state_class="measurement")
    client.put("/api/ha/settings", json={"url": "http://ha.local:8123", "token": ha.token})
    prop = client.post("/api/properties", json={"title": "Haus"}).json()["id"]
    setup = client.get(f"/api/properties/{prop}/setup").json()["setup"]
    client.put(f"/api/properties/{prop}/setup", json={"setup": setup | {"other": [SAUNA]}})
    out = client.post(f"/api/properties/{prop}/consumer-sensors/refresh").json()
    assert out["days"] == 0 and out["message_code"] == "consumer_sensor.unit_mismatch"
    assert out["message_params"]["unit"] == "W"


def test_wallbox_sensor_is_fetched_in_kwh_and_not_as_gas(client, ha, monkeypatch):
    monkeypatch.setattr(ha_client.HAClient, "statistics_daily", lambda *a, **k: [])
    ha.add("sensor.wallbox_energy", "5", "m³", device_class="gas")
    client.put("/api/ha/settings", json={"url": "http://ha.local:8123", "token": ha.token})
    prop = client.post("/api/properties", json={"title": "Haus"}).json()["id"]
    setup = client.get(f"/api/properties/{prop}/setup").json()["setup"]
    ev = {"name": "Familienauto", "ha_entity": "sensor.wallbox_energy"}
    saved = client.put(f"/api/properties/{prop}/setup", json={"setup": setup | {"ev": [ev]}}).json()
    assert saved["setup"]["ev"][0]["ha_entity"] == "sensor.wallbox_energy"
    assert [(s["entity_id"], s["unit"]) for s in saved["consumer_sensors"]] == [("sensor.wallbox_energy", "kWh")]
    out = client.post(f"/api/properties/{prop}/consumer-sensors/refresh").json()
    assert out["message_code"] == "consumer_sensor.unit_mismatch"  # a volume is no charging energy


def test_one_sensor_cannot_count_for_two_consumers(client):
    prop = client.post("/api/properties", json={"title": "Haus"}).json()["id"]
    setup = client.get(f"/api/properties/{prop}/setup").json()["setup"]
    twice = setup | {"ev": [{"ha_entity": "sensor.sauna_energy"}], "other": [SAUNA]}
    r = client.put(f"/api/properties/{prop}/setup", json={"setup": twice})
    assert r.status_code == 422 and r.json()["detail_code"] == "household.sensor_twice"
