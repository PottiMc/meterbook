"""Daily costs from a daily consumption series and the contracts in force."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta

from .model import Contract, MeterKind, Register, in_force
from .units import billing_factor


@dataclass
class DayCost:
    """Costs of a day; for feed-in the remuneration (positive = money to the owner).

    Consumption: base price and meter costs are positive, bonuses negative. Feed-in turns the signs
    of the fixed parts: the base price and meter costs (e.g. a separate feed-in meter) are deducted
    from the remuneration (negative), bonuses and credits add to it (positive).
    """

    energy: float = 0.0  # consumption × unit price (incl. price cap); feed-in: kWh × remuneration
    waste_water: float = 0.0  # volume × waste water price + waste water base price
    base: float = 0.0  # share of the base price for this day (feed-in: negative)
    meter: float = 0.0  # share of yearly meter costs (feed-in: negative)
    bonus: float = 0.0  # bonuses: negative (feed-in: positive)

    @property
    def total(self) -> float:
        return self.energy + self.waste_water + self.base + self.meter + self.bonus

    def add(self, other: DayCost) -> None:
        self.energy += other.energy
        self.waste_water += other.waste_water
        self.base += other.base
        self.meter += other.meter
        self.bonus += other.bonus


def days_in_year(year: int) -> int:
    return 366 if calendar.isleap(year) else 365


def contract_on(day: date, contracts: list[Contract]) -> Contract | None:
    """Contract in force on a day (see :func:`meterbook.domain.model.in_force`)."""
    return in_force(day, contracts)


def any_contract(start: date, end: date, contracts: list[Contract]) -> bool:
    """Whether a contract is in force on some day of ``start``..``end`` (see :func:`contract_on`).

    False: the range has no tariff, its costs are 0 for that reason (not because nothing was used).
    """
    if any((c.start is None or c.start <= end) and (c.end is None or c.end >= start) for c in contracts):
        return True
    if not contracts:
        return False
    # after its end the newest contract keeps running
    newest = max(contracts, key=lambda c: c.start or date.min)
    return newest.end is not None and newest.end < end


def _cap_period_days(contract: Contract) -> int:
    cap = contract.price_cap
    assert cap is not None
    return (cap.end - cap.start).days + 1


def _in_first_year(contract: Contract, day: date) -> bool:
    return contract.start is not None and contract.start <= day < contract.start + timedelta(days=365)


def _tier_period_days(contract: Contract, day: date) -> int:
    if contract.tier_period == "month":
        return calendar.monthrange(day.year, day.month)[1]
    return days_in_year(day.year)


def _energy_cost(contract: Contract, day: date, units: float, price: float, offset: float = 0.0) -> float:
    """Cost of ``units`` at the unit price ``price`` (currency per unit) or, with tiers, block by block.

    ``offset``: units of the day already billed (by a price cap) that fill the lowest blocks first.
    """
    if not contract.price_tiers:
        return units * price
    period_days = _tier_period_days(contract, day)
    cost, lower, left = 0.0, offset, units
    for limit, tier_price in contract.tier_prices_on(day):
        room = max(0.0, limit / period_days - lower)
        take = min(left, room)
        cost += take * tier_price / 100
        left -= take
        lower = max(lower, limit / period_days)
        if left <= 0:
            return cost
    return cost + left * price


def day_cost(
    day: date,
    consumption: float,
    contract: Contract | None,
    energy_factor: float = 1.0,
    energy_only: bool = False,
    register: Register = Register.SINGLE,
    waste_water_volume: float | None = None,
    meter_unit: str | None = None,
) -> DayCost:
    """Costs of one day.

    ``energy_only`` is used for submeters billed through their parent meter: only
    the unit price counts (base price, meter costs, bonus and the price cap
    contingent belong to the parent meter). ``waste_water_volume`` overrides the
    volume for the waste water price (main meter minus garden meters). The meter's
    unit and energy factor give the price units of the consumption (kWh of gas, 1,000
    gallons of water …).

    Feed-in: the energy is the remuneration earned; base price and meter costs are deducted from it
    and bonuses added (see :class:`DayCost`). A price cap is a consumption subsidy and does not apply.
    """
    cost = DayCost()
    if contract is None:
        return cost
    feed_in = contract.kind == MeterKind.ELECTRICITY_FEED_IN
    factor = billing_factor(contract.kind.value, meter_unit, energy_factor, contract.price_unit)
    energy_units = consumption * factor
    price = contract.unit_price_on(day, register) / 100
    tiered = bool(contract.price_tiers) and register in (Register.SINGLE, Register.HT) \
        and contract.feed_in_mode != "net_metering"
    if energy_only:
        cost.energy = _energy_cost(contract, day, energy_units, price) if tiered else energy_units * price
        return cost
    cap = None if feed_in else contract.price_cap
    if cap and cap.start <= day <= cap.end and (tiered or cap.reduced_price_ct / 100 < price):
        daily_contingent = cap.contingent / _cap_period_days(contract)
        capped = min(energy_units, daily_contingent)
        rest = energy_units - capped
        cost.energy = capped * cap.reduced_price_ct / 100 + (
            _energy_cost(contract, day, rest, price, capped) if tiered else rest * price)
    else:
        cost.energy = _energy_cost(contract, day, energy_units, price) if tiered else energy_units * price
    year_days = days_in_year(day.year)
    volume = consumption if waste_water_volume is None else waste_water_volume
    # waste water counts the volume (not the energy factor), converted to the price unit if one is set
    volume_factor = billing_factor(contract.kind.value, meter_unit, 1.0, contract.price_unit)
    cost.waste_water = (
        volume * volume_factor * contract.waste_water_share * contract.waste_water_price_on(day) / 100
        + contract.waste_water_base_price_on(day) / year_days
    )
    # consumption: fees are costs, bonuses reduce them; feed-in: fees reduce the remuneration, bonuses add
    sign = -1.0 if feed_in else 1.0
    cost.base = sign * contract.base_price_daily_on(day, year_days)
    cost.meter = sign * contract.meter_costs_yearly / year_days
    bonus = 0.0
    credit = contract.credit_yearly_on(day)
    if credit:
        bonus += credit / year_days
    if _in_first_year(contract, day):
        if contract.bonus_first_year:
            bonus += contract.bonus_first_year / 365
        if contract.bonus_percent:
            # a share of the energy costs (feed-in: of the remuneration)
            bonus += cost.energy * contract.bonus_percent / 100
    if contract.bonus_once and day == (contract.bonus_once_date or contract.start):
        bonus += contract.bonus_once
    cost.bonus = -sign * bonus
    return cost


def costs_for_range(
    daily: dict[date, float],
    contracts: list[Contract],
    start: date,
    end: date,
    energy_factor: float = 1.0,
    energy_only: bool = False,
    register: Register = Register.SINGLE,
    waste_water_daily: dict[date, float] | None = None,
    meter_unit: str | None = None,
) -> DayCost:
    """Sum of day costs for the inclusive range. Base price counts every contract day."""
    total = DayCost()
    day = start
    while day <= end:
        consumption = daily.get(day, 0.0)
        volume = waste_water_daily.get(day, consumption) if waste_water_daily is not None else None
        total.add(
            day_cost(day, consumption, contract_on(day, contracts), energy_factor, energy_only, register, volume,
                     meter_unit)
        )
        day += timedelta(days=1)
    return total
