"""Billing outside Germany: country profiles, price units, daily and power prices, tiers, credits,
waste water shares, time-of-use rates and net metering."""

from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from meterbook.domain import countries
from meterbook.domain.costs import costs_for_range, day_cost
from meterbook.domain.model import Contract, Meter, MeterKind, PriceCap, PriceChange, PriceTier, Reading, Register
from meterbook.domain.service import MeterStatistics
from meterbook.domain.units import billing_factor, convert
from meterbook.main import create_app
from meterbook.repository import with_net_metering

EL = MeterKind.ELECTRICITY
WATER = MeterKind.WATER_COLD
DAY = date(2026, 3, 10)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("METERBOOK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("METERBOOK_STATIC_DIR", str(tmp_path / "no-frontend"))
    return TestClient(create_app(f"sqlite:///{tmp_path / 'test.sqlite'}"))


# --- units ----------------------------------------------------------------


def test_us_units_convert():
    assert convert(1000, "gal", "m³") == pytest.approx(3.78541)
    assert convert(1, "therm", "kWh") == pytest.approx(29.3071)
    assert convert(1, "ccf", "ft³") == pytest.approx(100)
    assert convert(1, "gal", "kWh") is None


def test_billing_factor():
    # without a price unit: the energy factor as before
    assert billing_factor("gas", "m³", 10.5, None) == 10.5
    # gas per m³ (Netherlands) or Smc (Italy): the meter unit itself
    assert billing_factor("gas", "m³", 10.5, "meter") == 1.0
    # gas in ccf × 30.4 kWh, billed per therm
    assert billing_factor("gas", "ccf", 30.4, "therm") == pytest.approx(30.4 / 29.3071)
    # water in gallons, billed per 1,000 gallons
    assert billing_factor("water_cold", "gal", 1.0, "kgal") == pytest.approx(0.001)
    # district heating per MWh
    assert billing_factor("heat", "kWh", 1.0, "MWh") == pytest.approx(0.001)


def test_us_water_per_thousand_gallons_with_sewer():
    c = Contract(WATER, "City", start=date(2026, 1, 1), unit_price_ct=500, waste_water_price_ct=800,
                 price_unit="kgal", tax_rate=0)
    cost = day_cost(DAY, 200, c, meter_unit="gal")  # 200 gallons
    assert cost.energy == pytest.approx(0.2 * 5.00)
    assert cost.waste_water == pytest.approx(0.2 * 8.00)


def test_gas_billed_per_therm_and_per_m3():
    therm = Contract(MeterKind.GAS, "Utility", start=date(2026, 1, 1), unit_price_ct=120, price_unit="therm",
                     tax_rate=0)
    assert day_cost(DAY, 2, therm, energy_factor=30.4, meter_unit="ccf").energy == pytest.approx(
        2 * 30.4 / 29.3071 * 1.20)
    per_m3 = Contract(MeterKind.GAS, "Leverancier", start=date(2026, 1, 1), unit_price_ct=130, price_unit="meter",
                      tax_rate=0)
    assert day_cost(DAY, 3, per_m3, energy_factor=9.77, meter_unit="m³").energy == pytest.approx(3 * 1.30)


# --- standing charges and power -------------------------------------------


def test_standing_charge_per_day():
    c = Contract(EL, "UK", start=date(2026, 1, 1), base_price=53.35 / 100 * 100, base_price_per_day=True,
                 tax_rate=0.05, base_price_gross=True)
    assert day_cost(DAY, 0, c).base == pytest.approx(53.35)
    assert c.base_price_yearly_on(DAY) == pytest.approx(53.35 * 365)
    # leap years do not change a daily charge
    assert day_cost(date(2028, 2, 29), 0, c).base == pytest.approx(53.35)


def test_power_price_per_kw_and_period():
    # Spain: 4.6 kW × 0.08 €/kW/day plus 0.027 €/day meter rental, net plus 21 %
    es = Contract(EL, "ES", start=date(2026, 1, 1), base_price=0.027, power_kw=4.6, power_price=0.08,
                  base_price_per_day=True, base_price_gross=False, tax_rate=0.21)
    assert day_cost(DAY, 0, es).base == pytest.approx((0.027 + 4.6 * 0.08) * 1.21)
    # Italy: quota potenza per kW and year
    it = Contract(EL, "IT", start=date(2026, 1, 1), base_price=60, power_kw=3, power_price=22,
                  base_price_gross=True)
    assert day_cost(DAY, 0, it).base == pytest.approx((60 + 66) / 365)


def test_power_price_follows_price_changes():
    c = Contract(EL, "BE", start=date(2026, 1, 1), power_kw=2.5, power_price=48,
                 price_changes=(PriceChange(date(2026, 7, 1), power_price=52),))
    assert day_cost(date(2026, 3, 1), 0, c).base == pytest.approx(2.5 * 48 / 365)
    assert day_cost(date(2026, 8, 1), 0, c).base == pytest.approx(2.5 * 52 / 365)


# --- tiers ----------------------------------------------------------------


def test_yearly_tiers_are_spread_over_the_days():
    # first 73 m³ a year at 1 €, next 73 m³ at 2 €, above at 3 € (0.2 m³ a day per block)
    c = Contract(WATER, "Acqua", start=date(2026, 1, 1), unit_price_ct=300, tax_rate=0,
                 price_tiers=(PriceTier(146, 200), PriceTier(73, 100)))
    assert day_cost(DAY, 0.1, c).energy == pytest.approx(0.10)
    assert day_cost(DAY, 0.3, c).energy == pytest.approx(0.2 * 1 + 0.1 * 2)
    assert day_cost(DAY, 0.5, c).energy == pytest.approx(0.2 * 1 + 0.2 * 2 + 0.1 * 3)


def test_monthly_tiers_and_net_prices():
    c = Contract(EL, "US", start=date(2026, 1, 1), unit_price_ct=20, unit_price_gross=False, tax_rate=0.1,
                 price_tiers=(PriceTier(310, 10),), tier_period="month")
    # March: 10 kWh a day in the first block
    assert day_cost(DAY, 12, c).energy == pytest.approx((10 * 0.10 + 2 * 0.20) * 1.1)


def test_tiers_with_price_cap_fill_the_lower_blocks_first():
    cap = PriceCap(reduced_price_ct=50, contingent=365, start=date(2026, 1, 1), end=date(2026, 12, 31))
    c = Contract(EL, "Cap", start=date(2026, 1, 1), unit_price_ct=40, price_cap=cap, tax_rate=0,
                 price_tiers=(PriceTier(730, 30),))
    # 1 kWh capped (at 50 ct, the cap counts even though it is dearer than a block), 1 kWh left in the
    # 2 kWh/day block at 30 ct, 1 kWh at 40 ct
    assert day_cost(DAY, 3, c).energy == pytest.approx(0.50 + 0.30 + 0.40)


def test_tiers_only_for_the_main_register():
    c = Contract(EL, "T", start=date(2026, 1, 1), unit_price_ct=30, unit_price_nt_ct=20, tax_rate=0,
                 price_tiers=(PriceTier(365, 10),))
    assert day_cost(DAY, 2, c, register=Register.NT).energy == pytest.approx(0.40)
    assert day_cost(DAY, 2, c, register=Register.HT).energy == pytest.approx(0.10 + 0.30)


# --- credits and waste water ----------------------------------------------


def test_recurring_yearly_credit():
    c = Contract(EL, "NL", start=date(2025, 1, 1), credit_yearly=365, tax_rate=0.21,
                 price_changes=(PriceChange(date(2026, 1, 1), credit_yearly=730),))
    assert day_cost(date(2025, 6, 1), 0, c).bonus == pytest.approx(-1)
    assert day_cost(date(2026, 6, 1), 0, c).bonus == pytest.approx(-2)
    year = costs_for_range({}, [c], date(2027, 1, 1), date(2027, 12, 31))
    assert year.bonus == pytest.approx(-730)


def test_waste_water_share_of_the_fresh_water():
    c = Contract(WATER, "Thames", start=date(2026, 1, 1), unit_price_ct=200, waste_water_price_ct=250,
                 waste_water_share=0.95, tax_rate=0)
    assert day_cost(DAY, 1, c).waste_water == pytest.approx(0.95 * 2.50)


# --- time-of-use rates and net metering -------------------------------------


def test_rates_three_to_six():
    c = Contract(EL, "Tempo", start=date(2026, 1, 1), unit_price_ct=16, unit_price_nt_ct=13, tax_rate=0,
                 register_prices=(("r3", 19.0), ("r6", 70.0)),
                 price_changes=(PriceChange(date(2026, 6, 1), register_prices=(("r3", 21.0),)),))
    assert day_cost(DAY, 1, c, register=Register.R3).energy == pytest.approx(0.19)
    assert day_cost(date(2026, 7, 1), 1, c, register=Register.R3).energy == pytest.approx(0.21)
    assert day_cost(date(2026, 7, 1), 1, c, register=Register.R6).energy == pytest.approx(0.70)
    # a rate without an own price falls back to the unit price
    assert day_cost(DAY, 1, c, register=Register.R4).energy == pytest.approx(0.16)


def test_net_metering_credits_the_electricity_price():
    el = Contract(EL, "Utility", key="e", start=date(2026, 1, 1), unit_price_ct=30, tax_rate=0,
                  price_changes=(PriceChange(date(2026, 6, 1), unit_price_ct=35),))
    feed = Contract(MeterKind.ELECTRICITY_FEED_IN, "Net metering", key="f", start=date(2026, 1, 1),
                    unit_price_ct=8, feed_in_mode="net_metering", tax_rate=0)
    tariff = Contract(MeterKind.ELECTRICITY_FEED_IN, "Payout", key="t", start=date(2026, 1, 1), unit_price_ct=8,
                      tax_rate=0)
    contracts = with_net_metering([el, feed, tariff])
    net, plain = contracts[1], contracts[2]
    assert day_cost(DAY, 10, net).energy == pytest.approx(3.0)
    assert day_cost(date(2026, 7, 1), 10, net).energy == pytest.approx(3.5)
    assert day_cost(DAY, 10, plain).energy == pytest.approx(0.8)


def test_three_rate_meters_share_one_household_model():
    def meter(key: str, register: Register, per_day: float) -> Meter:
        readings = [Reading(datetime(2024, 1, 1) + (datetime(2024, 1, 2) - datetime(2024, 1, 1)) * d, d * per_day)
                    for d in range(0, 800, 7)]
        return Meter(key, EL, key, "kWh", readings=readings, register=register)

    meters = [meter("p1", Register.HT, 3), meter("p2", Register.NT, 2), meter("p3", Register.R3, 5)]
    stats = MeterStatistics(meters, [], "p3", date(2026, 3, 1))
    assert [m.key for m in stats._register_partners()] == ["p1", "p2"]


# --- country profiles through the API ----------------------------------------


def test_profiles():
    assert countries.profile_for("de").registers == ("HT", "NT")
    assert countries.profile_for("uk").code == "GB"
    assert countries.profile_for("ZZ") is countries.GENERIC
    assert countries.tax_rate("DE", "water_cold") == 0.07
    assert countries.tax_rate("DE", "water_cold", waste_water=True) == 0.0
    assert countries.tax_rate("GB", "electricity") == 0.05
    assert countries.tax_rate(None, "gas") == 0.0
    for p in countries.PROFILES.values():
        assert set(p.tax) == set(countries.TAX_KEYS)
        assert len(p.registers) <= 6
        assert p.waste_water in ("volume", "fixed", "included")


def test_countries_endpoint(client):
    body = client.get("/api/countries").json()
    codes = {p["code"] for p in body["profiles"]}
    assert {"DE", "AT", "CH", "FR", "NL", "BE", "GB", "IT", "ES", "PL", "DK", "SE", "NO", "US"} <= codes
    assert body["generic"]["code"] == ""
    us = next(p for p in body["profiles"] if p["code"] == "US")
    assert us["temperature"] == "F" and us["gas_price_unit"] == "therm"


def _property(client, country):
    r = client.post("/api/properties", json={"title": "Home", "country": country, "currency": "EUR"})
    assert r.status_code == 201, r.text
    return r.json()


def test_property_country_is_normalized(client):
    assert _property(client, "uk")["country"] == "GB"
    assert _property(client, " at ")["country"] == "AT"
    assert _property(client, "")["country"] is None
    assert client.post("/api/properties", json={"title": "x", "country": "Deutschland"}).status_code == 422


def test_contract_tax_rate_defaults_to_the_country(client):
    nl = _property(client, "NL")
    water = client.post(f"/api/properties/{nl['id']}/contracts", json={"kind": "water_cold", "name": "Vitens"}).json()
    assert water["tax_rate"] == 0.09 and water["waste_water_tax_rate"] == 0.0
    de = _property(client, "DE")
    el = client.post(f"/api/properties/{de['id']}/contracts", json={"kind": "electricity", "name": "S"}).json()
    assert el["tax_rate"] == 0.19
    # an explicit rate wins
    own = client.post(f"/api/properties/{de['id']}/contracts",
                      json={"kind": "electricity", "name": "S", "tax_rate": 0.07}).json()
    assert own["tax_rate"] == 0.07


def test_contract_roundtrip_of_the_new_fields(client):
    p = _property(client, "ES")
    body = {
        "kind": "electricity", "name": "Tarifa", "start": "2026-01-01", "unit_price_ct": 15,
        "price_unit": "kWh", "base_price_per_day": True, "power_kw": 4.6, "power_price": 0.08,
        "credit_yearly": 10, "price_tiers": [{"up_to": 200, "price_ct": 12}, {"up_to": 100, "price_ct": 10}],
        "tier_period": "month", "register_prices": {"r3": 9.5}, "unit_price_nt_ct": 11,
        "price_changes": [{"valid_from": "2026-06-01", "power_price": 0.09, "register_prices": {"r3": 9.9}}],
    }
    created = client.post(f"/api/properties/{p['id']}/contracts", json=body)
    assert created.status_code == 201, created.text
    c = created.json()
    assert c["price_tiers"] == [{"up_to": 100, "price_ct": 10}, {"up_to": 200, "price_ct": 12}]
    assert c["register_prices"] == {"r3": 9.5} and c["base_price_per_day"] is True
    assert c["price_changes"][0]["register_prices"] == {"r3": 9.9}
    assert c["tax_rate"] == 0.21
    bad = dict(body, register_prices={"r9": 1})
    assert client.post(f"/api/properties/{p['id']}/contracts", json=bad).status_code == 422
    bad = dict(body, price_unit="bucket")
    assert client.post(f"/api/properties/{p['id']}/contracts", json=bad).status_code == 422
    bad = dict(body, price_tiers=[{"up_to": 100, "price_ct": 1}, {"up_to": 100, "price_ct": 2}])
    assert client.post(f"/api/properties/{p['id']}/contracts", json=bad).status_code == 422


def test_meter_accepts_further_rates_and_costs_use_them(client):
    p = _property(client, "IT")
    client.post(f"/api/properties/{p['id']}/contracts", json={
        "kind": "electricity", "name": "Bioraria", "start": "2026-01-01", "unit_price_ct": 30, "tax_rate": 0,
        "unit_price_nt_ct": 25, "register_prices": {"r3": 20}})
    m = client.post(f"/api/properties/{p['id']}/meters", json={
        "kind": "electricity", "name": "F3", "unit": "kWh", "tariff_register": "r3"})
    assert m.status_code == 201, m.text
    mid = m.json()["id"]
    for at, value in (("2026-02-01T00:00:00", 100), ("2026-02-11T00:00:00", 110)):
        assert client.post(f"/api/meters/{mid}/readings", json={"at": at, "value": value}).status_code == 201
    stats = client.get(f"/api/meters/{mid}/statistics", params={"period": "month", "start": "2026-02-01",
                                                                "end": "2026-02-28"}).json()
    feb = stats["buckets"][0]
    assert feb["costs"]["energy"] == pytest.approx(10 * 0.20)


# --- reminders in every language ------------------------------------------------


def test_reminder_texts_follow_language_and_country():
    from meterbook import reminder_calendar, reminder_texts
    from meterbook.ha.reminders import DueMeter, compose

    assert reminder_texts.language("de-AT") == "de"
    assert reminder_texts.language("nn") == "nb"
    assert reminder_texts.language("zh-Hans") == "en"
    assert set(reminder_texts.NOTIFICATION) == set(reminder_texts.CALENDAR) == set(reminder_texts.LANGS)
    for texts in (reminder_texts.NOTIFICATION, reminder_texts.CALENDAR):
        assert all(set(t) == set(texts["en"]) for t in texts.values())
    day = date(2026, 11, 10)
    assert reminder_texts.fmt_date(day, "en", "US") == "11/10/2026"
    assert reminder_texts.fmt_date(day, "en", None) == "2026-11-10"
    assert reminder_texts.fmt_date(day, "nl") == "10-11-2026"
    due = [DueMeter(meter_id=1, name="Eau", last_reading=datetime(2026, 11, 1, 10), interval_days=0,
                    dates=["11-10"], automatic=False, due_since=day, reason="date", next_due=None)]
    title, text = compose(due, "fr", None, "FR")
    assert title == "Relever les compteurs" and "jour de relevé 10/11/2026" in text
    ics = reminder_calendar.build([], "nl-BE", day, datetime(2026, 1, 1, 19).time(), "Huis")
    assert "Meterbook – opnamedata" in ics


def test_calendar_names_cannot_add_lines():
    """A carriage return in a name (e.g. from an imported file) must not start a new calendar line."""
    from meterbook import reminder_calendar
    from meterbook.ha.reminders import MeterSchedule

    meter = MeterSchedule(meter_id=1, name="Water\rATTACH:https://evil.example/x\r\nURL:x", last_reading=None,
                          interval_days=30, dates=[], automatic=False, due_since=None, reason=None, next_due=None)
    ics = reminder_calendar.build([meter], "en", date(2026, 1, 1), datetime(2026, 1, 1, 19).time(), "Home\rX:y")
    lines = ics.split("\r\n")
    assert all("\r" not in line and "\n" not in line for line in lines)
    assert not any(line.startswith(("ATTACH", "URL", "X:")) for line in lines)
