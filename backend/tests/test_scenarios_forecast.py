"""Scenario tests of the forecast: household model, consumers, weather (bug fix round)."""

import math
from datetime import date, datetime, timedelta

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from meterbook.domain.consumers import Wx, day_features, parse_setup
from meterbook.domain.household_model import (Calibration, ModelForecaster, PvFit, WeatherScenarios, calibrate,
                                              fit_pv)
from meterbook.domain.model import Meter, MeterKind, Reading
from meterbook.domain.service import MeterStatistics
from meterbook.domain.weather_model import Temperature
from meterbook.main import create_app
from meterbook.weather import brightsky


def wx_for(d: date, offset: float = 0.0) -> Wx:
    t = 10 - 10 * math.cos(2 * math.pi * (d.timetuple().tm_yday - 20) / 365) + offset
    solar = max(0.3, 3.0 + 2.6 * math.cos(2 * math.pi * (d.timetuple().tm_yday - 172) / 365))
    return Wx(t, t - 4, t + 5, solar, 4.0)


def past_years(years=(2021, 2022, 2023), skip: set[date] | None = None) -> dict[int, dict[tuple[int, int], Wx]]:
    out = {}
    for y in years:
        out[y] = {}
        d = date(y, 1, 1)
        while d.year == y:
            if not skip or d not in skip:
                out[y][(d.month, d.day)] = wx_for(d, (y - 2022) * 1.5)
            d += timedelta(days=1)
    return out


def heat_pump_house(**heating) -> dict:
    return {"version": 2, "household": {},
            "heating": [{"type": "hp_air", "standard": "renovated", **heating}], "hot_water": [{"type": "heating"}]}


# --- calibration / range -----------------------------------------------------------------


def test_range_of_an_uncalibrated_model_is_not_artificially_narrow():
    """A new meter with 10 days of data keeps the details (factors 1, no residual known).
    The range must then contain the model uncertainty, not only the weather spread."""
    hh = parse_setup({"version": 2, "household": {}}, 2, 120)
    start = date(2025, 11, 20)
    features = {start + timedelta(days=i): day_features(hh, start + timedelta(days=i),
                                                        wx_for(start + timedelta(days=i)))["main"]
                for i in range(10)}
    actual = {d: 9.0 for d in features}
    cal = calibrate(actual, features)
    assert cal.days == 10 and cal.factors == {"household": 1.0}
    scen = WeatherScenarios(measured={d: wx_for(d) for d in features}, years=past_years()).with_damping()
    fc = ModelForecaster(hh, "main", cal, scen, start + timedelta(days=9))
    expected, low, high = fc.range(date(2026, 1, 1), date(2026, 12, 31))
    total = sum(expected.values())
    assert high - low > 0.3 * total  # was ±1 %: only the (tiny) weather spread of the base load


def test_calibration_ignores_non_finite_values():
    """A broken day (NaN/inf from a faulty import or sensor) must not turn every factor into NaN."""
    hh = parse_setup(heat_pump_house(), 2, 140)
    start = date(2024, 1, 1)
    actual, features = {}, {}
    for i in range(400):
        d = start + timedelta(days=i)
        f = day_features(hh, d, wx_for(d))["main"]
        features[d] = f
        actual[d] = 0.8 * f["heating:0"] + f["household"] + 0.9 * f["hot_water:0"]
    actual[start + timedelta(days=50)] = float("nan")
    actual[start + timedelta(days=60)] = float("inf")
    features[start + timedelta(days=70)] = {**features[start + timedelta(days=70)], "household": float("nan")}
    cal = calibrate(actual, features)
    assert all(math.isfinite(v) for v in cal.factors.values())
    assert math.isfinite(cal.rest) and math.isfinite(cal.sigma)
    assert 0.7 < cal.factors["heating:0"] < 0.95


# --- weather scenarios ---------------------------------------------------------------------


def test_scenarios_stay_aligned_with_their_year_when_a_day_is_missing():
    """Each scenario is one weather year. A missing day in one year must not shift the later
    years by one position (the 10th–90th percentile would mix years)."""
    years = past_years((2021, 2022, 2023), skip={date(2021, 3, 10)})
    scen = WeatherScenarios(years=years)
    values = scen.for_day(date(2026, 3, 10))
    assert len(values) == 3
    assert values[2].t_mean == pytest.approx(wx_for(date(2023, 3, 10), 1.5).t_mean)


def test_forecast_without_complete_weather_years_does_not_collapse_to_zero():
    """Only partial past years (e.g. a new DWD station): beyond the 10-day forecast the model
    must still use the weather of the same season instead of forecasting (almost) nothing."""
    hh = parse_setup(heat_pump_house(), 2, 140)
    start = date(2024, 7, 1)
    measured = {start + timedelta(days=i): wx_for(start + timedelta(days=i)) for i in range(365)}
    scen = WeatherScenarios(measured=measured).with_damping()
    assert scen.years == {}  # two half years
    cal = Calibration(factors={}, days=0)
    last = start + timedelta(days=364)
    fc = ModelForecaster(hh, "main", cal, scen, last)
    expected, low, high = fc.range(date(2026, 4, 1), date(2026, 4, 30))
    by_details = sum(sum(day_features(hh, d, wx_for(d)).get("main").values()) for d in expected)
    assert sum(expected.values()) == pytest.approx(by_details, rel=0.15)


def test_leap_day_and_turn_of_the_year():
    years = past_years((2021, 2022, 2023, 2024))
    scen = WeatherScenarios(years=years).with_damping()
    assert len(scen.for_day(date(2028, 2, 29))) == 4
    hh = parse_setup(heat_pump_house(), 2, 140)
    fc = ModelForecaster(hh, "main", Calibration(factors={}, days=0), scen, date(2026, 12, 15))
    expected, low, high = fc.range(date(2026, 12, 1), date(2027, 1, 31))
    assert min(expected) == date(2026, 12, 16) and max(expected) == date(2027, 1, 31)
    assert len(expected) == 47 and all(v > 0 for v in expected.values())
    assert low <= sum(expected.values()) <= high


# --- consumers -------------------------------------------------------------------------------


def year_of(setup: dict, role: str, persons: int = 2, area: float = 140, year: int = 2025) -> dict[str, float]:
    hh = parse_setup(setup | {"version": 2}, persons, area)
    hh.heating_degree_days_year = 2200
    out: dict[str, float] = {}
    d = date(year, 1, 1)
    while d.year == year:
        for k, v in day_features(hh, d, wx_for(d))[role].items():
            out[k] = out.get(k, 0.0) + v
        d += timedelta(days=1)
    return out


def test_hot_water_via_pellet_heating_is_not_electricity():
    setup = {"household": {}, "heating": [{"type": "pellets", "standard": "renovated"}], "hot_water": [{"type": "heating"}]}
    main = year_of(setup, "main")
    assert "hot_water:0" not in main  # was ~2000 kWh hot water on the electricity meter
    heat = year_of(setup, "heat")
    assert heat["hot_water:0"] > 1000 and heat["heating:0"] > heat["hot_water:0"]


def test_pool_season_over_the_turn_of_the_year():
    """A season from November to March (e.g. southern hemisphere or a heated indoor pool) must
    not silently switch the pool off for the whole year."""
    pool = {"enabled": True, "season_from": 11, "season_to": 3, "pump_w": 400, "pump_hours": 6}
    hh = parse_setup({"version": 2, "household": {}, "pool": pool}, 2, 120)
    assert day_features(hh, date(2025, 12, 15), wx_for(date(2025, 12, 15)))["main"].get("pool", 0) > 0
    assert day_features(hh, date(2025, 2, 15), wx_for(date(2025, 2, 15)))["main"].get("pool", 0) > 0
    assert "pool" not in day_features(hh, date(2025, 7, 15), wx_for(date(2025, 7, 15)))["main"]


@pytest.mark.parametrize("persons", [0, -1])
def test_household_without_persons_does_not_crash(persons):
    hh = parse_setup({"version": 2, "household": {"persons": persons}, "hot_water": [{"type": "instant_heater"}]},
                     None, 0)
    f = day_features(hh, date(2025, 3, 1), wx_for(date(2025, 3, 1)))
    assert all(math.isfinite(v) and v >= 0 for role in f.values() for v in role.values())


def test_heat_pump_metering_follows_the_heat_pump_of_the_day():
    """Old heat pump via the main meter until 2025, new one with its own meter and tariff since:
    the years before still contain the old heat pump on the main meter."""
    setup = {"household": {}, "heating": [
        {"type": "hp_air", "metering": "main", "until": "2024-12-31"},
        {"type": "hp_ground", "metering": "separate", "since": "2025-01-01"}]}
    hh = parse_setup(setup | {"version": 2}, 2, 140)
    old = day_features(hh, date(2024, 1, 15), wx_for(date(2024, 1, 15)))
    new = day_features(hh, date(2025, 1, 15), wx_for(date(2025, 1, 15)))
    assert old["main"].get("heating:0", 0) > 0
    assert "heating:1" not in new["main"] and new["heat_pump"]["heating:1"] > 0
    # a heat pump that will be replaced in the future is still the current one
    planned = {"household": {}, "heating": [{"type": "hp_air", "metering": "separate", "until": "2030-12-31"}]}
    hh = parse_setup(planned | {"version": 2}, 2, 140)
    assert "heating:0" not in day_features(hh, date(2025, 1, 15), wx_for(date(2025, 1, 15)))["main"]


# --- API: setup, preview, location -------------------------------------------------------------


class FakeBrightSky:
    """Hourly weather without network; counts the requests. ``gap`` days have too few hours."""

    def __init__(self, gap: set[date] | None = None, solar: bool = True):
        self.requests = 0
        self.gap = gap or set()
        self.solar = solar

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests += 1
        q = dict(request.url.params)
        first, last = date.fromisoformat(q["date"]), date.fromisoformat(q["last_date"])
        weather, d = [], first
        while d < last:
            hours = range(6) if d in self.gap else range(24)
            for h in hours:
                row = {"timestamp": f"{d.isoformat()}T{h:02d}:00:00+01:00",
                       "temperature": wx_for(d).t_mean + (h - 12) * 0.2,
                       "sunshine": 30 if 8 <= h <= 16 else 0, "source_id": 2 if d >= date.today() else 1}
                if self.solar:
                    row["solar"] = 0.3 if 8 <= h <= 16 else 0.0
                weather.append(row)
            d += timedelta(days=1)
        return httpx.Response(200, json={"weather": weather, "sources": [
            {"id": 1, "observation_type": "historical"}, {"id": 2, "observation_type": "forecast"}]})


@pytest.fixture
def fake_sky(monkeypatch):
    fake = FakeBrightSky()
    monkeypatch.setattr(brightsky, "DEFAULT_TRANSPORT", httpx.MockTransport(fake.handler))
    return fake


@pytest.fixture
def client(tmp_path, monkeypatch, fake_sky):
    monkeypatch.setenv("METERBOOK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("METERBOOK_STATIC_DIR", str(tmp_path / "none"))
    return TestClient(create_app(f"sqlite:///{tmp_path / 't.sqlite'}", run_scheduler=False))


def test_setup_of_a_property_with_zero_persons_can_be_opened(client, tmp_path):
    # The API rejects 0 now; older databases can still hold it.
    prop = client.post("/api/properties", json={"title": "Leer", "household_size": 1, "living_area": 1}).json()["id"]
    import sqlite3
    with sqlite3.connect(tmp_path / "t.sqlite") as db:
        db.execute("update property set household_size = 0, living_area = 0 where id = ?", (prop,))
    out = client.get(f"/api/properties/{prop}/setup")
    assert out.status_code == 200  # was 500: persons 0 violates the setup schema (≥ 1)
    assert out.json()["setup"]["household"]["persons"] is None


def test_preview_uses_the_edited_setup_also_for_the_first_estimate(client):
    """Without history the forecast is the estimate from the setup. The live preview must
    reflect the edited setup (here: a heat pump on the main meter), not the saved one."""
    prop = client.post("/api/properties", json={"title": "Haus", "household_size": 2, "living_area": 150}).json()["id"]
    meter = client.post(f"/api/properties/{prop}/meters", json={"kind": "electricity", "name": "Strom", "unit": "kWh"}).json()
    client.post(f"/api/meters/{meter['id']}/readings", json={"at": f"{date.today().isoformat()}T00:00:00", "value": 100})
    saved = client.get(f"/api/properties/{prop}/setup").json()["setup"]
    before = client.post(f"/api/properties/{prop}/setup/preview", json=saved).json()
    edited = saved | {"heating": [{"type": "electric_direct"}]}
    after = client.post(f"/api/properties/{prop}/setup/preview", json=edited).json()
    assert before[0]["method"] == after[0]["method"] == "estimate"
    assert after[0]["projected"] > before[0]["projected"]


def test_moving_the_location_replaces_the_weather_of_the_old_place(client, fake_sky):
    prop = client.post("/api/properties", json={"title": "Haus", "household_size": 2, "living_area": 120}).json()["id"]
    client.put(f"/api/properties/{prop}/setup", json={"latitude": 51.31, "longitude": 9.48})
    assert client.post(f"/api/properties/{prop}/weather/refresh").json()["service_days"] > 1000
    assert client.get(f"/api/properties/{prop}/setup").json()["weather_days"] > 1000
    client.put(f"/api/properties/{prop}/setup", json={"latitude": 53.55, "longitude": 9.99})
    assert client.get(f"/api/properties/{prop}/setup").json()["weather_days"] == 0
    # unchanged location (e.g. saving the setup again) keeps the weather
    client.post(f"/api/properties/{prop}/weather/refresh")
    client.put(f"/api/properties/{prop}/setup", json={"latitude": 53.5501, "longitude": 9.9899})
    assert client.get(f"/api/properties/{prop}/setup").json()["weather_days"] > 1000


def test_weather_refresh_does_not_fetch_the_whole_history_again(client, fake_sky):
    """Days Bright Sky cannot deliver (station outage, no solar values) must not make every
    refresh (every six hours) download all years again."""
    fake_sky.gap = {date.today() - timedelta(days=400)}
    fake_sky.solar = False
    prop = client.post("/api/properties", json={"title": "Haus", "household_size": 2, "living_area": 120}).json()["id"]
    client.put(f"/api/properties/{prop}/setup", json={"latitude": 51.31, "longitude": 9.48})
    client.post(f"/api/properties/{prop}/weather/refresh")
    first = fake_sky.requests
    assert first > 10
    fake_sky.requests = 0
    client.post(f"/api/properties/{prop}/weather/refresh")
    assert fake_sky.requests <= 2


# --- PV and measured submeter --------------------------------------------------------------------


def test_pv_fit_keeps_measured_load_out_of_the_load_scale():
    """Grid draw = s × modelled house load + measured heat pump − PV self-consumption. The load
    scale must correct the model only; the measured heat pump is known."""
    rng = np.random.default_rng(3)
    start = date(2026, 5, 1)
    house, hp, yields, actual = {}, {}, {}, {}
    from meterbook.domain.consumers import pv_split_array

    for i in range(150):
        d = start + timedelta(days=i)
        house[d] = 10 + rng.normal(0, 0.5)
        hp[d] = 5 + 20 * (i % 7 == 0) + rng.uniform(0, 10)
        yields[d] = (rng.uniform(5, 50), 5.0)
        load = 1.3 * house[d] + hp[d]
        actual[d] = float(load - pv_split_array(np.array([load]), np.array([yields[d][0]]), 5.0)[0])
    base = {d: house[d] + hp[d] for d in house}
    fit, quality = fit_pv(base, yields, actual, None, fixed=hp)
    old, _ = fit_pv(base, yields, actual, None)  # without the split the heat pump is scaled as well
    assert fit.fixed_unscaled and not old.fixed_unscaled
    assert quality.r2 > 0.95
    assert fit.load_scale > old.load_scale + 0.05  # the prior pulls both towards 1


def test_measured_submeter_is_not_scaled_in_the_main_meter_forecast():
    """Main meter with PV and a heat pump submeter: the heat pump share in the forecast and in the
    consumer split of the meter equals the submeter's own forecast."""
    hh = parse_setup(heat_pump_house(metering="submeter") | {"pv": {"kwp": 10, "battery_kwh": 5}}, 2, 140)
    scen = WeatherScenarios(years=past_years()).with_damping()
    last = date(2026, 11, 30)
    sub = ModelForecaster(hh, "heat_pump", Calibration(factors={}), scen, last)
    main = ModelForecaster(hh, "main", Calibration(factors={}), scen, last, addon=sub, pv=PvFit(1.5, 1.0, True))
    jan = (date(2027, 1, 1), date(2027, 1, 31))
    hp = sub.breakdown(*jan)
    parts = main.breakdown(*jan)
    assert parts["heating:0"] == pytest.approx(hp["heating:0"])
    house = sum(day_features(hh, d, wx_for(d))["main"]["household"] for d in
                (jan[0] + timedelta(days=i) for i in range(31)))
    assert parts["household"] == pytest.approx(1.5 * house, rel=0.05)
    expected, _, _ = main.range(*jan)
    gross = sum(v for k, v in parts.items() if k != "pv")
    assert sum(expected.values()) == pytest.approx(gross + parts["pv"], rel=0.01)
    assert -parts["pv"] <= gross  # PV self-consumption never exceeds the load


# --- own outdoor sensor ---------------------------------------------------------------------------


def test_own_sensor_offset_carries_over_to_forecast_and_past_years(tmp_path):
    """Calibrated on a sensor that reads 2 K warmer than the DWD station, the forecast must not
    use the (colder) DWD values as they are: that would overestimate every heating forecast."""
    from sqlalchemy.orm import Session

    from meterbook import models
    from meterbook.db import Database
    from meterbook.weather import store

    db = Database(f"sqlite:///{tmp_path / 'w.sqlite'}")
    db.create_all()
    today = date(2026, 12, 1)
    with Session(db.engine) as s:
        prop = models.Property(title="Haus", temperature_source="ha")
        s.add(prop)
        s.flush()
        d = date(2023, 1, 1)
        while d < today:
            t = wx_for(d).t_mean
            s.add(models.WeatherDay(property_id=prop.id, day=d, source="dwd", kind="historical", t_mean=t,
                                    t_min=t - 4, t_max=t + 5, solar_kwh_m2=2.0))
            if d >= date(2026, 6, 1) and d != date(2026, 9, 1):
                s.add(models.WeatherDay(property_id=prop.id, day=d, source="ha", kind="historical", t_mean=t + 2))
            d += timedelta(days=1)
        s.add(models.WeatherDay(property_id=prop.id, day=today, source="dwd", kind="forecast", t_mean=1.0))
        s.commit()
        scen = store.weather_inputs(s, prop, today)
        assert scen.measured[date(2026, 9, 1)].t_mean == pytest.approx(wx_for(date(2026, 9, 1)).t_mean + 2)
        assert scen.forecast[today].t_mean == pytest.approx(3.0)
        assert scen.years[2024][(1, 15)].t_mean == pytest.approx(wx_for(date(2024, 1, 15)).t_mean + 2)
        temps, normals = store.temperature_sets(s, prop, date(2026, 10, 1), date(2026, 12, 31), today)
        assert temps[today].t_mean == pytest.approx(3.0)
        dwd_normal = sum(wx_for(date(y, 10, 15)).t_mean for y in (2023, 2024, 2025, 2026)) / 4
        assert normals[date(2026, 10, 15)].t_mean == pytest.approx(dwd_normal + 2, abs=0.3)
        prop.temperature_source = "dwd"
        assert store.weather_inputs(s, prop, today).forecast[today].t_mean == pytest.approx(1.0)


def test_pv_load_scale_only_applies_while_the_pv_system_runs():
    """The load scale comes from days with PV. Days before the installation (or after its
    removal) follow the first calibration stage, also in the split of the year."""
    hh = parse_setup({"version": 2, "household": {}, "pv": {"kwp": 8, "since": "2027-03-01"}}, 2, 120)
    scen = WeatherScenarios(years=past_years()).with_damping()
    fc = ModelForecaster(hh, "main", Calibration(factors={}), scen, date(2026, 11, 30), pv=PvFit(1.4, 1.0, True))
    jan = fc.breakdown(date(2027, 1, 1), date(2027, 1, 31))
    plain = ModelForecaster(hh, "main", Calibration(factors={}), scen, date(2026, 11, 30))
    assert jan["household"] == pytest.approx(plain.breakdown(date(2027, 1, 1), date(2027, 1, 31))["household"])
    exp_pv, _, _ = fc.range(date(2027, 1, 1), date(2027, 1, 31))
    exp_plain, _, _ = plain.range(date(2027, 1, 1), date(2027, 1, 31))
    assert sum(exp_pv.values()) == pytest.approx(sum(exp_plain.values()))
    june = fc.breakdown(date(2027, 6, 1), date(2027, 6, 30))
    assert june["household"] == pytest.approx(1.4 * plain.breakdown(date(2027, 6, 1), date(2027, 6, 30))["household"])


def test_model_pages_of_a_broken_virtual_meter_answer_422(client, tmp_path):
    """A virtual meter whose formula refers to itself (or to a deleted meter) must give a clear
    error on the model pages, not an internal server error."""
    import sqlite3

    prop = client.post("/api/properties", json={"title": "Haus", "household_size": 2, "living_area": 120}).json()["id"]
    real = client.post(f"/api/properties/{prop}/meters", json={"kind": "electricity", "name": "Strom", "unit": "kWh"}).json()
    virtual = client.post(f"/api/properties/{prop}/meters", json={"kind": "electricity", "name": "Rest", "unit": "kWh",
                                                                  "formula": f"[{real['id']}]"}).json()
    with sqlite3.connect(tmp_path / "t.sqlite") as con:
        con.execute("update meter set formula = ? where id = ?", (f"[{virtual['id']}] + 1", virtual["id"]))
    for url in (f"/api/meters/{virtual['id']}/model", f"/api/meters/{virtual['id']}/forecast-model"):
        assert client.get(url).status_code == 422, url


def test_main_meter_with_pv_reports_the_mean_grid_draw_as_scale_of_its_error():
    """With PV the quality (r², error per day) is that of the grid draw; the mean day it is compared
    with must be the grid draw as well, not the estimated load including self-consumption."""
    hh = parse_setup({"version": 2, "household": {}, "pv": {"kwp": 8, "since": "2020-01-01"}}, 2, 120)
    start = date(2026, 5, 1)
    days = [start + timedelta(days=i) for i in range(150)]
    scen = WeatherScenarios(measured={d: wx_for(d) for d in days}, years=past_years()).with_damping()
    rng = np.random.default_rng(5)
    value, readings = 1000.0, []
    for d in days:
        readings.append(Reading(datetime.combine(d, datetime.min.time()), value))
        value += max(0.5, 6 + rng.normal(0, 1.5) - 2 * math.cos(2 * math.pi * (d.timetuple().tm_yday - 172) / 365))
    meter = Meter("1", MeterKind.ELECTRICITY, "Strom", "kWh", readings=readings)
    stats = MeterStatistics([meter], [], "1", today=days[-1], household=hh, scenarios=scen)
    assert stats.forecast_method == "model" and stats.pv_fit is not None
    grid = stats.series.total(days[0], days[-2]) / (len(days) - 1)
    assert stats.calibration.mean_actual == pytest.approx(grid, rel=0.05)
    assert stats.calibration.mae < stats.calibration.mean_actual
