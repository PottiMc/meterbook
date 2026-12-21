"""Feed-in with monthly payouts: the grid operator pays advances on the remuneration and settles the year.

Example: a plant from 20.05.2026, payouts of 73 € on the 15th from 15.06.2026, settled by calendar year;
the following years have 11 payouts (none in January).
"""

from datetime import date, datetime, timedelta

import pytest

from meterbook.domain.model import Contract, Meter, MeterKind, Reading
from meterbook.domain.periods import Period
from meterbook.domain.service import MeterStatistics

FEED = MeterKind.ELECTRICITY_FEED_IN
PRICE_CT = 7.86


def meter(start: date, end: date, per_day: float) -> Meter:
    days = (end - start).days
    readings = [Reading(datetime.combine(start + timedelta(days=d), datetime.min.time()), d * per_day)
                for d in range(0, days + 1, 7)]
    return Meter("pv", FEED, "Einspeisung", "kWh", readings=readings)


def contract(**kw) -> Contract:
    return Contract(FEED, "Einspeisung", start=date(2026, 5, 20), unit_price_ct=PRICE_CT, tax_rate=0,
                    advance_amount=73, advance_day=15, advance_first_due=date(2026, 6, 15), **kw)


def test_year_counts_the_payouts_due_in_it_and_says_what_is_still_owed():
    m = meter(date(2026, 5, 20), date(2026, 12, 16), 30)
    stats = MeterStatistics([m], [contract()], "pv", today=date(2026, 12, 17))
    year = stats.bucket(date(2026, 1, 1), date(2026, 12, 31), "2026", period=Period.YEAR)
    assert year is not None and year.feed_in
    # settled by calendar year: the payouts of 15.06.–15.12. count whole, as on the settlement
    assert not year.advances_prorated
    assert year.advances_total == pytest.approx(7 * 73)
    assert year.advances_paid == pytest.approx(7 * 73)
    # positive balance: remuneration earned exceeds the payouts, the operator still owes the difference
    assert year.balance == pytest.approx(year.projected_costs - 7 * 73)
    assert year.balance > 0
    # half a year of sunshine says nothing about next year's payouts
    assert year.recommended_advance is None


def test_payouts_above_the_remuneration_are_paid_back():
    m = meter(date(2026, 5, 20), date(2026, 12, 16), 5)  # little sun: about 85 € in the year
    stats = MeterStatistics([m], [contract()], "pv", today=date(2026, 12, 17))
    year = stats.bucket(date(2026, 1, 1), date(2026, 12, 31), "2026", period=Period.YEAR)
    assert year is not None
    assert year.balance == pytest.approx(year.projected_costs - 511)
    assert year.balance < 0


def test_full_year_gives_the_payout_to_expect():
    m = meter(date(2026, 5, 20), date(2028, 1, 5), 20)
    stats = MeterStatistics([m], [contract(advance_skip_months=(1,))], "pv", today=date(2028, 1, 6))
    year = stats.bucket(date(2027, 1, 1), date(2027, 12, 31), "2027", period=Period.YEAR)
    assert year is not None
    assert year.advances_total == pytest.approx(11 * 73)  # no payout in January
    revenue = year.projected_costs
    assert revenue == pytest.approx(365 * 20 * PRICE_CT / 100, rel=0.01)
    # the year's remuneration spread over its 11 payouts
    assert year.recommended_advance == pytest.approx(revenue / 11, rel=0.01)


def test_months_still_count_the_share_of_their_days():
    m = meter(date(2026, 5, 20), date(2026, 12, 16), 30)
    stats = MeterStatistics([m], [contract()], "pv", today=date(2026, 12, 17))
    july = stats.bucket(date(2026, 7, 1), date(2026, 7, 31), "07/2026", period=Period.MONTH)
    assert july is not None and july.advances_prorated
    assert july.advances_total == pytest.approx(73 * 14 / 30 + 73 * 17 / 31)


def test_new_payout_from_the_next_plan_counts_from_its_date():
    from meterbook.domain.model import PriceChange

    # the next plan lowers the payouts to 60 € from February 2027 (none in January)
    c = contract(advance_skip_months=(1,), price_changes=[PriceChange(date(2027, 2, 1), advance_amount=60)])
    m = meter(date(2026, 5, 20), date(2027, 3, 20), 20)
    stats = MeterStatistics([m], [c], "pv", today=date(2027, 3, 21))
    y2026 = stats.bucket(date(2026, 1, 1), date(2026, 12, 31), "2026", period=Period.YEAR)
    y2027 = stats.bucket(date(2027, 1, 1), date(2027, 12, 31), "2027", period=Period.YEAR)
    assert y2026 is not None and y2026.advances_total == pytest.approx(7 * 73)
    assert y2027 is not None and y2027.advances_total == pytest.approx(11 * 60)
    assert y2027.advances_paid == pytest.approx(2 * 60)  # 15.02. and 15.03.


def test_meter_fee_lowers_and_bonus_raises_the_remuneration():
    m = meter(date(2026, 5, 20), date(2028, 1, 5), 20)
    plain = MeterStatistics([m], [contract()], "pv", today=date(2028, 1, 6))
    fees = MeterStatistics([m], [contract(meter_costs_yearly=20, bonus_once=50, bonus_once_date=date(2027, 3, 1))],
                           "pv", today=date(2028, 1, 6))
    base = plain.bucket(date(2027, 1, 1), date(2027, 12, 31), "2027", period=Period.YEAR)
    year = fees.bucket(date(2027, 1, 1), date(2027, 12, 31), "2027", period=Period.YEAR)
    assert base is not None and year is not None
    assert year.costs.meter == pytest.approx(-20)
    assert year.costs.bonus == pytest.approx(50)
    # remuneration: kWh × tariff − meter fee + bonus
    assert year.projected_costs == pytest.approx(base.projected_costs - 20 + 50)
    # still owed to the owner = remuneration − payouts
    assert year.balance == pytest.approx(year.projected_costs - year.advances_total)
    assert year.balance == pytest.approx(base.balance + 30)
    assert not year.price_cap
