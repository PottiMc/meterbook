"""Daily costs from a daily consumption series and the contracts in force."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta

from .model import Contract, Register


@dataclass
class DayCost:
    energy: float = 0.0  # consumption × unit price (incl. price cap)
    waste_water: float = 0.0  # volume × waste water price + waste water base price
    base: float = 0.0  # share of the base price for this day
    meter: float = 0.0  # share of yearly meter costs
    bonus: float = 0.0  # negative: bonuses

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
    """Contract in force on a day.

    On overlapping boundary days the later contract wins. After the end of the
    newest contract it keeps running (contracts renew until a successor is
    entered). Before the first contract there is none.
    """
    covering = [c for c in contracts if c.covers(day)]
    if covering:
        return max(covering, key=lambda c: c.start or date.min)
    ended = [c for c in contracts if c.end is not None and c.end < day]
    if not ended:
        return None
    newest = max(contracts, key=lambda c: c.start or date.min)
    return newest if newest.end is not None and newest.end < day else None


def _cap_period_days(contract: Contract) -> int:
    cap = contract.price_cap
    assert cap is not None
    return (cap.end - cap.start).days + 1


def _in_first_year(contract: Contract, day: date) -> bool:
    return contract.start is not None and contract.start <= day < contract.start + timedelta(days=365)


def day_cost(
    day: date,
    consumption: float,
    contract: Contract | None,
    energy_factor: float = 1.0,
    energy_only: bool = False,
    register: Register = Register.SINGLE,
    waste_water_volume: float | None = None,
) -> DayCost:
    """Costs of one day.

    ``energy_only`` is used for submeters billed through their parent meter: only
    the unit price counts (base price, meter costs, bonus and the price cap
    contingent belong to the parent meter). ``waste_water_volume`` overrides the
    volume for the waste water price (main meter minus garden meters).
    """
    cost = DayCost()
    if contract is None:
        return cost
    energy_units = consumption * energy_factor
    price = contract.unit_price_on(day, register) / 100
    if energy_only:
        cost.energy = energy_units * price
        return cost
    cap = contract.price_cap
    if cap and cap.start <= day <= cap.end and cap.reduced_price_ct / 100 < price:
        daily_contingent = cap.contingent / _cap_period_days(contract)
        capped = min(energy_units, daily_contingent)
        cost.energy = capped * cap.reduced_price_ct / 100 + (energy_units - capped) * price
    else:
        cost.energy = energy_units * price
    year_days = days_in_year(day.year)
    volume = consumption if waste_water_volume is None else waste_water_volume
    cost.waste_water = (
        volume * contract.waste_water_price_on(day) / 100 + contract.waste_water_base_price_on(day) / year_days
    )
    cost.base = contract.base_price_yearly_on(day) / year_days
    cost.meter = contract.meter_costs_yearly / year_days
    if _in_first_year(contract, day):
        if contract.bonus_first_year:
            cost.bonus -= contract.bonus_first_year / 365
        if contract.bonus_percent:
            cost.bonus -= cost.energy * contract.bonus_percent / 100
    if contract.bonus_once and day == (contract.bonus_once_date or contract.start):
        cost.bonus -= contract.bonus_once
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
) -> DayCost:
    """Sum of day costs for the inclusive range. Base price counts every contract day."""
    total = DayCost()
    day = start
    while day <= end:
        consumption = daily.get(day, 0.0)
        volume = waste_water_daily.get(day, consumption) if waste_water_daily is not None else None
        total.add(
            day_cost(day, consumption, contract_on(day, contracts), energy_factor, energy_only, register, volume)
        )
        day += timedelta(days=1)
    return total
