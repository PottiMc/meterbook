"""The consumer-based household model: plausibility, calibration, validity dates."""

import math
from datetime import date, datetime, timedelta

import pytest

from meterbook.domain.consumers import Wx, day_features, parse_setup, pv_split
from meterbook.domain.household_model import Calibration, ModelForecaster, WeatherScenarios, calibrate


def wx_for(d: date) -> Wx:
    t = 10 - 10 * math.cos(2 * math.pi * (d.timetuple().tm_yday - 20) / 365)
    solar = max(0.3, 3.0 - 2.6 * math.cos(2 * math.pi * (d.timetuple().tm_yday - 172) / 365) * -1)
    return Wx(t, t - 4, t + 5, solar, 4.0)


def year_total(setup: dict, role: str = "main", persons: int = 2, area: float = 120) -> float:
    hh = parse_setup(setup | {"version": 2}, persons, area)
    hh.heating_degree_days_year = sum(max(0, 15 - wx_for(date(2025, 1, 1) + timedelta(days=i)).t_mean)
                                      for i in range(365))
    return sum(sum(day_features(hh, d, wx_for(d))[role].values())
               for d in (date(2025, 1, 1) + timedelta(days=i) for i in range(365)))


def test_household_only_matches_the_electricity_benchmark():
    """Stromspiegel für Deutschland 2023 (see domain/model_defaults.py)."""
    assert year_total({"household": {}}, persons=3) == pytest.approx(3600, rel=0.05)


def test_instant_heater_and_boiler_add_a_lot():
    base = year_total({"household": {}}, persons=4)
    instant = year_total({"household": {}, "hot_water": [{"type": "instant_heater"}]}, persons=4)
    boiler = year_total({"household": {}, "hot_water": [{"type": "electric_boiler", "tank_litres": 120}]}, persons=4)
    assert 1800 < instant - base < 3200  # ≈ 600 kWh per person
    assert boiler > instant  # standby losses of the tank


def test_heat_pump_house():
    setup = {"household": {}, "heating": [{"type": "hp_air", "standard": "renovated"}], "hot_water": [{"type": "heating"}]}
    total = year_total(setup, persons=2, area=150)
    heat_pump_part = total - year_total({"household": {}}, persons=2, area=150)
    assert 3000 < heat_pump_part < 6500  # 15 000 kWh heat / SCOP ≈ 3–3.5 plus hot water


def test_gas_heating_goes_to_gas_meter():
    setup = {"household": {}, "heating": [{"type": "gas_condensing", "standard": "unrenovated"}]}
    assert year_total(setup, role="gas", area=120) == pytest.approx(120 * 200 / 0.98, rel=0.05)


def test_pool_ev_cooling_details_matter():
    base = year_total({"household": {}})
    pool = year_total({"household": {}, "pool": {"enabled": True, "volume_m3": 40, "pump_w": 800, "pump_hours": 10,
                                                   "heating": "heat_pump", "target_temp": 28, "cover": False}})
    small_pool = year_total({"household": {}, "pool": {"enabled": True, "volume_m3": 15, "pump_w": 300, "pump_hours": 6}})
    ev = year_total({"household": {}, "ev": [{"km_year": 20000, "kwh_100km": 20, "home_share": 0.9}]})
    assert pool - base > small_pool - base > 0
    assert ev - base == pytest.approx(20000 / 100 * 20 * 0.9 * 1.1, rel=0.1)
    cooling = year_total({"household": {}, "cooling": {"enabled": True, "usage": "often"}})
    assert cooling > base


def test_validity_dates():
    setup = {"household": {}, "ev": [{"km_year": 15000, "since": "2025-07-01"}], "version": 2}
    hh = parse_setup(setup, 2, 120)
    before = day_features(hh, date(2025, 6, 30), wx_for(date(2025, 6, 30)))["main"]
    after = day_features(hh, date(2025, 7, 1), wx_for(date(2025, 7, 1)))["main"]
    assert "ev:0" not in before and after["ev:0"] > 0


def test_pv_split_with_battery():
    self_use, feed = pv_split(10, 30, 0)
    self_bat, feed_bat = pv_split(10, 30, 10)
    assert self_use == pytest.approx(4) and feed == pytest.approx(26)
    assert self_bat > self_use and feed_bat < feed
    assert pv_split(10, 0, 10) == (0.0, 0.0)


def test_calibration_learns_wrong_details_and_forecasts():
    setup = {"version": 2, "household": {}, "heating": [{"type": "hp_air", "standard": "renovated"}]}
    hh = parse_setup(setup, 2, 120)
    hh.set_climate([[wx_for(date(2025, 1, 1) + timedelta(days=i)).t_mean for i in range(365)]])
    start = date(2024, 1, 1)
    measured, actual, features = {}, {}, {}
    for i in range(600):
        d = start + timedelta(days=i)
        wx = wx_for(d)
        measured[d] = wx
        f = day_features(hh, d, wx)["main"]
        features[d] = f
        actual[d] = 1.6 * f["heating:0"] + 0.8 * f["household"]  # house worse insulated, thrifty household
    cal = calibrate(actual, features)
    # the prior (details are right) pulls a little towards 1; the direction must be clear
    assert 1.4 < cal.factors["heating:0"] < 1.7
    # the base load is hard to tell from the heat pump's standby: it keeps closer to the details
    assert 0.65 < cal.factors["household"] < 1.0
    assert cal.r2 > 0.95
    years = {}
    for y in (2021, 2022, 2023):
        years[y] = {}
        for i in range(365):
            d = date(y, 1, 1) + timedelta(days=i)
            w = wx_for(d)
            years[y][(d.month, d.day)] = Wx(w.t_mean + (y - 2022) * 1.5, w.t_min, w.t_max, w.solar, 4)
    scen = WeatherScenarios(measured=measured, years=years)
    fc = ModelForecaster(hh, "main", cal, scen, start + timedelta(days=599))
    expected, low, high = fc.range(date(2025, 9, 1), date(2025, 12, 31))
    total = sum(expected.values())
    assert low < total < high
    parts = fc.breakdown(date(2025, 9, 1), date(2025, 12, 31))
    assert parts["heating:0"] > parts["household"]


def test_few_days_keep_the_details():
    cal = calibrate({date(2025, 1, 1): 50.0}, {date(2025, 1, 1): {"household": 8.0}})
    assert cal.factors == {"household": 1.0} and isinstance(cal, Calibration)


def test_heat_pump_cooling_counts_in_summer_on_the_heat_pump():
    setup = {"household": {}, "heating": [{"type": "hp_air", "metering": "submeter", "cooling": True}]}
    hh = parse_setup(setup | {"version": 2}, 2, 150)
    summer = day_features(hh, date(2025, 7, 20), Wx(24, 17, 32, 6.0, 10))["heat_pump"]
    winter = day_features(hh, date(2025, 1, 20), Wx(0, -3, 3, 0.8, 1))["heat_pump"]
    assert summer["hp_cooling:0"] > 0 and "hp_cooling:0" not in winter
    no_cooling = parse_setup({"version": 2, "household": {}, "heating": [{"type": "hp_air"}]}, 2, 150)
    assert "hp_cooling:0" not in day_features(no_cooling, date(2025, 7, 20), Wx(24, 17, 32, 6.0, 10))["heat_pump"]


def test_build_year_renovation_and_heat_pump_details():
    from meterbook.domain import model_defaults as D

    assert D.heat_demand_from_year(1965, None) == 190
    assert D.heat_demand_from_year(1965, {"roof": True, "facade": True, "windows": True}) == pytest.approx(190 * 0.55)
    assert D.heat_demand_from_year(2018, {"roof": True}) == 50  # renovation only counts for older houses
    old = {"household": {}, "heating": [{"type": "hp_air", "build_year": 1965}]}
    renovated = {"household": {}, "heating": [{"type": "hp_air", "build_year": 1965,
                                                "renovation": {"roof": True, "facade": True, "windows": True}}]}
    radiators = {"household": {}, "heating": [{"type": "hp_air", "build_year": 1965, "flow_temp": 55}]}
    assert year_total(old, area=150) > year_total(renovated, area=150)
    assert year_total(radiators, area=150) > year_total(old, area=150)
    small = {"household": {}, "heating": [{"type": "hp_air", "build_year": 1965, "hp_power_kw": 4}]}
    assert year_total(small, area=150) > year_total(old, area=150)  # heating rod on cold days
    good_scop = {"household": {}, "heating": [{"type": "hp_air", "build_year": 1965, "scop": 4.5}]}
    assert year_total(good_scop, area=150) < year_total(old, area=150)


def test_heat_pump_size_matters_beyond_the_heating_rod():
    base = {"household": {}, "heating": [{"type": "hp_air", "standard": "new_2016"}]}
    right = year_total(base | {"heating": [{**base["heating"][0], "hp_power_kw": 6}]}, area=150)
    oversized = year_total(base | {"heating": [{**base["heating"][0], "hp_power_kw": 18}]}, area=150)
    on_off = year_total(base | {"heating": [{**base["heating"][0], "hp_power_kw": 18, "inverter": False}]}, area=150)
    assert oversized > right  # more standby/pump power, more cycling in mild weather
    assert on_off > oversized
    hh = parse_setup({"version": 2, "household": {}, "heating": [{"type": "hp_air", "hp_power_kw": 18}]}, 2, 150)
    summer = day_features(hh, date(2025, 7, 20), Wx(22, 15, 29, 6.0, 10))["heat_pump"]["heating:0~aux"]
    assert summer > 0.3  # standby of an 18 kW unit also in summer


def test_solar_thermal_covers_hot_water_and_supports_heating():
    boiler = {"household": {}, "hot_water": [{"type": "electric_boiler", "tank_litres": 300}]}
    with_solar = {"household": {}, "hot_water": [{"type": "electric_boiler", "tank_litres": 300,
                                                   "solar_thermal": {"enabled": True, "area_m2": 6}}]}
    saved = year_total(boiler, persons=4) - year_total(with_solar, persons=4)
    hot_water = year_total(boiler, persons=4) - year_total({"household": {}}, persons=4)
    assert 0.35 * hot_water < saved < 0.8 * hot_water  # typical solar fraction 50–65 %
    tubes = {"household": {}, "hot_water": [{"type": "electric_boiler", "tank_litres": 300,
                                              "solar_thermal": {"enabled": True, "area_m2": 6, "collector": "tube"}}]}
    assert year_total(tubes, persons=4) < year_total(with_solar, persons=4)
    heating = {"type": "gas_condensing", "standard": "renovated"}
    no_support = {"household": {}, "heating": [heating],
                  "hot_water": [{"type": "heating", "solar_thermal": {"enabled": True, "area_m2": 12}}]}
    support = {"household": {}, "heating": [heating],
               "hot_water": [{"type": "heating", "solar_thermal": {"enabled": True, "area_m2": 12, "heating_support": True}}]}
    assert year_total(support, role="gas") < year_total(no_support, role="gas")


def test_heat_pump_cooling_and_hot_water_have_plausible_size():
    """Plausibility: an air-source heat pump with floor cooling in a well-insulated house uses roughly
    2.5–3.5 kWh/day for cooling and about 2 kWh/day for hot water (compressor only) in summer."""
    setup = {"household": {}, "heating": [{"type": "hp_air", "metering": "submeter", "kwh_m2": 75,
                                            "cooling": True, "cooling_limit": 25}],
             "hot_water": [{"type": "heating"}]}
    hh = parse_setup(setup | {"version": 2}, 2, 170)
    hh.heating_degree_days_year = 2000
    hot_day = day_features(hh, date(2026, 8, 10), Wx(22, 16, 28, 5.5, 9))["heat_pump"]
    assert 2 < hot_day["hp_cooling:0"] < 10  # was ~11 kWh with the old per-m² rule
    assert 1.2 < hot_day["hot_water:0"] < 2.2
    november = day_features(hh, date(2026, 11, 15), Wx(4, 1, 7, 0.8, 1))["heat_pump"]
    assert november["hot_water:0"] > hot_day["hot_water:0"]  # colder inlet water, lower COP


def test_hot_water_is_not_wiped_out_by_an_overestimated_summer_consumer():
    """Hot water is nearly constant: when cooling is overestimated, the data cannot tell the two
    apart, so hot water must stay close to the details instead of dropping to the lower bound."""
    setup = {"household": {}, "heating": [{"type": "hp_air", "metering": "separate", "kwh_m2": 75,
                                            "cooling": True, "cooling_limit": 25}],
             "hot_water": [{"type": "heating"}]}
    hh = parse_setup(setup | {"version": 2}, 2, 170)
    import random

    rng = random.Random(7)
    actual, features = {}, {}
    for i in range(200):
        d = date(2026, 5, 6) + timedelta(days=i)
        base = wx_for(d)
        t = base.t_mean + 3 + 4 * math.sin(i * 0.9)  # warm summer with changing weather
        wx = Wx(t, t - 5, t + 6, base.solar, 6.0)
        f = day_features(hh, d, wx)["heat_pump"]
        features[d] = f
        # real cooling runs at a steady pace while switched on (June–August), not by degree days
        cooling = 3.0 if 6 <= d.month <= 8 else 0.0
        actual[d] = max(0.0, 0.6 * f.get("heating:0", 0) + 1.2 * f["hot_water:0"] + cooling + rng.gauss(0, 1.5))
    cal = calibrate(actual, features)
    assert cal.factors["hot_water:0"] > 0.8


def test_main_meter_takes_heat_pump_factors_from_its_submeter():
    """One heat pump, one factor: the main meter must not learn its own heating factor from
    the years before the submeter was installed (that showed 71 % vs. 32 % on two pages)."""
    from meterbook.domain.model import Meter, MeterKind, Reading
    from meterbook.domain.service import MeterStatistics
    from meterbook.domain.weather_model import Temperature

    setup = {"version": 2, "household": {}, "heating": [{"type": "hp_air", "standard": "renovated", "metering": "submeter"}]}
    hh = parse_setup(setup, 2, 140)
    start, n_days, sub_from = date(2024, 1, 1), 700, 510
    measured, temps = {}, {}
    main_readings, sub_readings, main_value, sub_value = [], [], 0.0, 0.0
    for i in range(n_days + 1):
        d = start + timedelta(days=i)
        wx = wx_for(d)
        measured[d], temps[d] = wx, Temperature(wx.t_mean, "measured")
        at = datetime.combine(d, datetime.min.time())
        main_readings.append(Reading(at, main_value))
        if i >= sub_from:
            sub_readings.append(Reading(at, sub_value))
        roles = day_features(hh, d, wx)
        hp_true = sum(roles["heat_pump"].values()) * (0.3 if i < sub_from else 0.65)
        main_value += 0.9 * roles["main"]["household"] + hp_true
        if i >= sub_from:
            sub_value += hp_true
    main = Meter("1", MeterKind.ELECTRICITY, "Strom", "kWh", readings=main_readings)
    sub = Meter("2", MeterKind.HEAT_PUMP, "WP", "kWh", readings=sub_readings, parent_key="1")
    scen = WeatherScenarios(measured=measured)
    today = start + timedelta(days=n_days)
    args = dict(today=today, temperatures=temps, household=hh, scenarios=scen)
    sub_stats = MeterStatistics([main, sub], [], "2", **args)
    main_stats = MeterStatistics([main, sub], [], "1", **args)
    assert sub_stats.forecast_method == main_stats.forecast_method == "model"
    sub_factor = sub_stats.forecaster.consumer_factors()["heating:0"]
    assert sub_factor > 0.5
    assert main_stats.forecaster.consumer_factors()["heating:0"] == pytest.approx(sub_factor)
    assert "heating:0" not in main_stats.calibration.factors  # not calibrated twice


def test_cooling_season_follows_the_damped_daily_maximum():
    """No fixed months: a single hot day after cool ones needs no cooling, a heat wave does –
    also in April or October."""
    from meterbook.domain.consumers import damp

    setup = {"household": {}, "heating": [{"type": "hp_air", "metering": "submeter", "cooling": True}]}
    hh = parse_setup(setup | {"version": 2}, 2, 150)
    start = date(2026, 9, 1)
    maxima = [20, 20, 20, 28, 20, 20, 28, 30, 31, 32, 30]  # one hot day, later a heat wave
    days = damp({start + timedelta(days=i): Wx(t - 6, t - 11, t, 5.0, 8) for i, t in enumerate(maxima)})
    cooling = [day_features(hh, d, days[d])["heat_pump"].get("hp_cooling:0", 0.0) for d in sorted(days)]
    assert cooling[3] == 0  # single hot day: damped maximum (20 + 28) / 2 = 24, not above the limit
    undamped = day_features(hh, start + timedelta(days=3), Wx(22, 17, 28, 5.0, 8))["heat_pump"]
    assert undamped.get("hp_cooling:0", 0) > 0  # without the history it would cool
    assert all(c == 0 for c in cooling[:3])
    assert cooling[9] > cooling[7] > 0  # the house heats up during the heat wave
    april = damp({date(2026, 4, 20) + timedelta(days=i): Wx(22, 15, 29, 6.0, 10) for i in range(4)})
    assert day_features(hh, date(2026, 4, 23), april[date(2026, 4, 23)])["heat_pump"].get("hp_cooling:0", 0) > 0
