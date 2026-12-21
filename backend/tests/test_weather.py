"""Weather data, degree-day model and setup-based forecasts."""

import math
from datetime import date, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from meterbook.domain.consumption import DailySeries
from meterbook.domain.model import Meter, MeterKind, Reading
from meterbook.domain.service import MeterStatistics
from meterbook.domain.setup import Setup, annual_estimate, temperature_dependent
from meterbook.domain.weather_model import Temperature, WeatherForecaster, fit, hdd
from meterbook.main import create_app
from meterbook.weather import brightsky, openmeteo
from meterbook.weather.providers import in_germany


def seasonal_temp(d: date) -> float:
    return 10 - 10 * math.cos(2 * math.pi * (d.timetuple().tm_yday - 20) / 365)


def test_hdd():
    assert hdd(5, 15) == 10 and hdd(20, 15) == 0


def test_fit_recovers_base_load_and_slope():
    start = date(2024, 1, 1)
    temps, values = {}, {}
    for i in range(400):
        d = start + timedelta(days=i)
        t = seasonal_temp(d)
        temps[d] = Temperature(t, "measured")
        values[d] = 4 + 1.5 * hdd(t, 15) + (0.3 if i % 2 else -0.3)
    series = DailySeries(values=values, first=datetime(2024, 1, 1), last=datetime.combine(start + timedelta(days=399), datetime.max.time()))
    model = fit(series, temps, start, start + timedelta(days=399))
    assert model is not None and model.base_temp == 15
    assert model.intercept == pytest.approx(4, abs=0.1) and model.slope == pytest.approx(1.5, abs=0.02)
    assert model.r2 > 0.95
    forecaster = WeatherForecaster(model, {date(2025, 2, 10): Temperature(0, "forecast", 1.0)}, start + timedelta(days=399))
    day = forecaster.day(date(2025, 2, 10))
    assert day.expected == pytest.approx(4 + 1.5 * 15, abs=0.3) and day.low < day.expected < day.high


def test_fit_refuses_without_temperature_effect():
    start = date(2024, 1, 1)
    temps = {start + timedelta(days=i): Temperature(seasonal_temp(start + timedelta(days=i)), "measured") for i in range(200)}
    values = {d: 5.0 + (i % 3) for i, d in enumerate(temps)}
    series = DailySeries(values=values, first=datetime(2024, 1, 1), last=datetime(2024, 7, 18))
    assert fit(series, temps, start, start + timedelta(days=199)) is None


def test_setup_decides_temperature_dependence():
    main = Meter("1", MeterKind.ELECTRICITY, "Strom", "kWh")
    water = Meter("2", MeterKind.WATER_COLD, "Wasser", "m³")
    hp = Meter("3", MeterKind.HEAT_PUMP, "WP", "kWh")
    one_meter = Setup(heating="heat_pump", heat_pump_metering="main")
    separate = Setup(heating="heat_pump", heat_pump_metering="separate")
    assert temperature_dependent(main, one_meter)[0] is True
    assert temperature_dependent(main, separate)[0] is False
    assert temperature_dependent(hp, separate)[0] is True
    assert temperature_dependent(water, one_meter)[0] is False
    assert temperature_dependent(water, one_meter, "yes")[0] is True
    boiler = annual_estimate(main, Setup(hot_water="electric_boiler", persons=3))
    plain = annual_estimate(main, Setup(persons=3))
    assert boiler > plain


def test_statistics_use_weather_model_for_heating_meter():
    start = date(2024, 1, 1)
    readings, value = [], 0.0
    temps = {}
    for i in range(800):
        d = start + timedelta(days=i)
        temps[d] = Temperature(seasonal_temp(d), "measured" if i < 600 else "normal", 2.0)
        if i < 600:
            readings.append(Reading(datetime.combine(d, datetime.min.time()), value))
            value += 2 + 1.2 * hdd(temps[d].t_mean, 15)
    hp = Meter("1", MeterKind.HEAT_PUMP, "WP", "kWh", readings=readings)
    stats = MeterStatistics([hp], [], "1", today=start + timedelta(days=600), temperatures=temps,
                            normals={d: Temperature(seasonal_temp(d), "normal", 2.0) for d in temps})
    assert stats.forecast_method == "weather" and stats.sensitive
    b = stats.bucket(date(2025, 8, 1), date(2025, 12, 31), "x")
    expected = sum(2 + 1.2 * hdd(seasonal_temp(d), 15) for d in temps if date(2025, 8, 22) <= d <= date(2025, 12, 31))
    assert b.forecast_consumption == pytest.approx(expected, rel=0.05)
    assert b.forecast_low < b.forecast_consumption < b.forecast_high
    full = stats.bucket(date(2024, 2, 1), date(2024, 2, 29), "feb", period=None)
    assert full.t_mean is not None and full.hdd is not None
    assert full.weather_adjusted == pytest.approx(full.consumption, rel=0.05)  # same weather as the normal


def test_estimate_without_history():
    meter = Meter("1", MeterKind.ELECTRICITY, "Strom", "kWh", readings=[Reading(datetime(2026, 1, 1), 0)])
    stats = MeterStatistics([meter], [], "1", today=date(2026, 1, 2), setup=Setup(persons=2))
    assert stats.forecast_method == "estimate"
    b = stats.bucket(date(2026, 1, 1), date(2026, 12, 31), "2026")
    assert b.projected_consumption == pytest.approx(2200, rel=0.02)


# --- Bright Sky and API ----------------------------------------------------------------


def fake_brightsky(request: httpx.Request) -> httpx.Response:
    q = dict(request.url.params)
    first, last = date.fromisoformat(q["date"]), date.fromisoformat(q["last_date"])
    weather, d = [], first
    while d < last:
        kind_id = 2 if d >= date(2026, 11, 27) else 1
        for h in range(24):
            weather.append({"timestamp": f"{d.isoformat()}T{h:02d}:00:00+01:00", "temperature": seasonal_temp(d) + (h - 12) * 0.2,
                            "sunshine": 30 if 8 <= h <= 16 else 0, "source_id": kind_id})
        d += timedelta(days=1)
    return httpx.Response(200, json={"weather": weather, "sources": [
        {"id": 1, "observation_type": "historical"}, {"id": 2, "observation_type": "forecast"}]})


def fake_openmeteo(request: httpx.Request) -> httpx.Response:
    q = dict(request.url.params)
    assert q["timezone"] == "auto" and "temperature_2m_mean" in q["daily"]
    if request.url.host.startswith("archive-api"):
        first, last = date.fromisoformat(q["start_date"]), date.fromisoformat(q["end_date"])
    else:
        first = date.today() - timedelta(days=int(q["past_days"]))
        last = date.today() + timedelta(days=int(q["forecast_days"]) - 1)
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    archive = request.url.host.startswith("archive-api")
    # the archive has no values yet for the last three days
    missing = {d for d in days if archive and d >= date.today() - timedelta(days=3)}
    mean = [None if d in missing else seasonal_temp(d) + (0 if archive else 0.5) for d in days]
    return httpx.Response(200, json={"daily": {
        "time": [d.isoformat() for d in days],
        "temperature_2m_mean": mean,
        "temperature_2m_min": [None if m is None else m - 4 for m in mean],
        "temperature_2m_max": [None if m is None else m + 4 for m in mean],
        "sunshine_duration": [None if m is None else 18000.0 for m in mean],
        "shortwave_radiation_sum": [None if m is None else 7.2 for m in mean],
    }})


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("METERBOOK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("METERBOOK_STATIC_DIR", str(tmp_path / "none"))
    monkeypatch.setattr(brightsky, "DEFAULT_TRANSPORT", httpx.MockTransport(fake_brightsky))
    monkeypatch.setattr(openmeteo, "DEFAULT_TRANSPORT", httpx.MockTransport(fake_openmeteo))
    return TestClient(create_app(f"sqlite:///{tmp_path / 't.sqlite'}", run_scheduler=False))


def test_fetch_aggregates_hours():
    brightsky.DEFAULT_TRANSPORT = httpx.MockTransport(fake_brightsky)
    try:
        days = brightsky.fetch(51.313, 9.4797, date(2026, 11, 25), date(2026, 11, 28))
    finally:
        brightsky.DEFAULT_TRANSPORT = None
    assert [d.day for d in days] == [date(2026, 11, 25), date(2026, 11, 26), date(2026, 11, 27), date(2026, 11, 28)]
    assert days[0].t_mean == pytest.approx(seasonal_temp(date(2026, 11, 25)) - 0.1, abs=0.01)
    assert days[0].sunshine_h == pytest.approx(4.5) and days[3].kind == "forecast"
    assert brightsky.round_location(51.3127, 9.4797) == (51.31, 9.48)


def test_setup_location_and_weather_api(client):
    prop = client.post("/api/properties", json={"title": "Haus", "household_size": 2, "living_area": 120}).json()["id"]
    assert client.put(f"/api/properties/{prop}/setup", json={"setup": {"heating": [{"type": "kohle"}]}}).status_code == 422
    out = client.put(f"/api/properties/{prop}/setup", json={
        "setup": {"heating": [{"type": "hp_air", "metering": "submeter"}], "hot_water": [{"type": "heating"}],
                  "pv": {"kwp": 8.4}},
        "latitude": 51.31274, "longitude": 9.47968}).json()
    assert out["latitude"] == 51.31 and out["setup"]["pv"]["kwp"] == 8.4
    assert out["setup"]["household"]["persons"] == 2
    meter = client.post(f"/api/properties/{prop}/meters", json={"kind": "electricity", "name": "Strom", "unit": "kWh"}).json()
    client.post(f"/api/meters/{meter['id']}/readings", json={"at": "2026-10-01T00:00:00", "value": 100})
    client.post(f"/api/meters/{meter['id']}/readings", json={"at": "2026-11-01T00:00:00", "value": 400})
    refreshed = client.post(f"/api/properties/{prop}/weather/refresh").json()
    assert refreshed["service"] == "dwd" and refreshed["service_days"] > 1000
    weather = client.get(f"/api/properties/{prop}/weather", params={"period": "month", "start": "2026-01-01",
                                                                   "end": "2026-12-31"}).json()
    assert len(weather["points"]) == 12 and weather["points"][0]["t_mean"] is not None
    model = client.get(f"/api/meters/{meter['id']}/forecast-model").json()
    assert model["temperature_dependent"] is True and "heat pump" in model["reason"]
    stats = client.get(f"/api/meters/{meter['id']}/statistics", params={"period": "month"}).json()
    assert stats["temperature_dependent"] is True
    assert any(b["t_mean"] is not None for b in stats["buckets"])


def test_open_meteo_combines_archive_and_forecast():
    openmeteo.DEFAULT_TRANSPORT = httpx.MockTransport(fake_openmeteo)
    today = date.today()
    try:
        days = openmeteo.fetch(40.4168, -3.7038, today - timedelta(days=800), today + timedelta(days=5))
    finally:
        openmeteo.DEFAULT_TRANSPORT = None
    by_day = {d.day: d for d in days}
    assert len(days) == 806 and min(by_day) == today - timedelta(days=800)
    old, recent, ahead = by_day[today - timedelta(days=30)], by_day[today - timedelta(days=1)], by_day[today + timedelta(days=2)]
    assert old.kind == "historical" and old.t_mean == pytest.approx(seasonal_temp(old.day))  # from the archive
    assert recent.kind == "historical" and recent.t_mean == pytest.approx(seasonal_temp(recent.day) + 0.5)  # forecast API
    assert ahead.kind == "forecast"
    assert old.sunshine_h == 5.0 and old.solar_kwh_m2 == 2.0 and old.t_min == pytest.approx(old.t_mean - 4)


def test_open_meteo_error_message():
    openmeteo.DEFAULT_TRANSPORT = httpx.MockTransport(
        lambda r: httpx.Response(400, json={"error": True, "reason": "Latitude must be in range of -90 to 90°."}))
    try:
        with pytest.raises(openmeteo.WeatherError, match="400: Latitude"):
            openmeteo.fetch(40.0, -3.0, date.today() - timedelta(days=3), date.today())
    finally:
        openmeteo.DEFAULT_TRANSPORT = None


@pytest.mark.parametrize("module", [openmeteo, brightsky])
def test_a_web_page_instead_of_the_weather_service_is_a_weather_error(module):
    """A captive portal or a maintenance page answers 200 with HTML."""
    module.DEFAULT_TRANSPORT = httpx.MockTransport(lambda r: httpx.Response(200, text="<html>Wartung</html>"))
    try:
        with pytest.raises(module.WeatherError):
            module.fetch(51.3, 9.5, date.today() - timedelta(days=3), date.today())
    finally:
        module.DEFAULT_TRANSPORT = None


@pytest.mark.parametrize("lat,lon,expected", [
    (52.52, 13.40, True), (48.14, 11.58, True), (53.55, 9.99, True), (49.44, 7.77, True), (47.67, 9.17, True),
    (54.90, 8.31, True), (51.15, 14.99, True), (50.78, 6.08, True), (47.41, 10.28, True),
    (48.58, 7.75, False), (47.56, 7.59, False), (47.80, 13.04, False), (50.08, 14.42, False),
    (49.61, 6.13, False), (52.37, 4.90, False), (55.68, 12.57, False), (53.43, 14.55, False), (40.42, -3.70, False),
])
def test_in_germany(lat, lon, expected):
    assert in_germany(lat, lon) is expected


def test_service_follows_location_and_setting(client):
    prop = client.post("/api/properties", json={"title": "Casa", "household_size": 2}).json()["id"]
    out = client.put(f"/api/properties/{prop}/setup", json={"latitude": 40.4168, "longitude": -3.7038}).json()
    assert out["weather_provider"] == "auto" and out["weather_service"] == "open-meteo"
    assert out["temperature_source"] == "service"
    refreshed = client.post(f"/api/properties/{prop}/weather/refresh").json()
    assert refreshed["service"] == "open-meteo" and refreshed["service_days"] > 1000
    assert refreshed["message"] == "updated"
    weather = client.get(f"/api/properties/{prop}/weather", params={"period": "month"}).json()
    assert any(p["t_mean"] is not None for p in weather["points"])
    assert client.get(f"/api/properties/{prop}/setup").json()["weather_days"] > 1000

    # a fixed service, then a move to Germany with the automatic choice: old data is dropped
    out = client.put(f"/api/properties/{prop}/setup", json={"weather_provider": "dwd"}).json()
    assert out["weather_service"] == "dwd" and out["weather_days"] == 0
    out = client.put(f"/api/properties/{prop}/setup", json={"weather_provider": "auto", "latitude": 49.45,
                                                              "longitude": 7.75}).json()
    assert out["weather_service"] == "dwd"
    assert client.post(f"/api/properties/{prop}/weather/refresh").json()["service"] == "dwd"
    # saving the same location again keeps the data
    days = client.get(f"/api/properties/{prop}/setup").json()["weather_days"]
    assert client.put(f"/api/properties/{prop}/setup", json={"latitude": 49.45, "longitude": 7.75}).json()[
        "weather_days"] == days > 0


def test_one_property_failing_does_not_stop_the_weather_of_the_others(client, monkeypatch):
    from meterbook import weather_api
    from meterbook.ha import scheduler

    first = client.post("/api/properties", json={"title": "A"}).json()["id"]
    second = client.post("/api/properties", json={"title": "B"}).json()["id"]
    for prop in (first, second):
        client.put(f"/api/properties/{prop}/setup", json={"setup": {}, "latitude": 51.31, "longitude": 9.48})
    original = weather_api.refresh_property_weather

    def refresh(session, prop):
        if prop.id == first:
            raise RuntimeError("bug")
        return original(session, prop)

    monkeypatch.setattr(weather_api, "refresh_property_weather", refresh)
    assert scheduler.refresh_weather(client.app.state.db) > 1000
