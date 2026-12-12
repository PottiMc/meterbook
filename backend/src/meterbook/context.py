"""Everything a MeterStatistics needs for one property: meters, contracts,
temperatures, normals, household setup and marked exception periods.

Loading and calibrating all of this takes a while with years of daily readings, and one
page asks for it several times (statistics, heatmap, model, …). The loaded data and the
MeterStatistics built on it are therefore kept in memory until the next write to the
database (see ``db.data_generation``) or the next day.
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import models, repository
from .db import data_generation
from .domain.model import Contract, Meter
from .domain.service import MeterStatistics
from .domain.consumers import Household, parse_setup
from .domain.household_model import WeatherScenarios
from .domain.setup import Setup
from .domain.weather_model import Temperature
from .ha import consumer_sensors
from .weather import store


@dataclass
class PropertyContext:
    property: models.Property
    meters: list[Meter]
    contracts: list[Contract]
    temperatures: dict[date, Temperature]
    normals: dict[date, Temperature]
    setup: Setup
    exceptions: list[models.ExceptionPeriod]
    today: date
    household: Household | None = None
    scenarios: WeatherScenarios | None = None
    # statistics per meter key, shared by every request on the same data (None: not shared)
    _stats: dict[str, MeterStatistics] | None = field(default=None, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def excluded_days(self, meter_key: str) -> set[date]:
        days: set[date] = set()
        for e in self.exceptions:
            if e.meter_id is None or str(e.meter_id) == meter_key:
                day = e.start
                while day <= e.end:
                    days.add(day)
                    day += timedelta(days=1)
        return days

    def private(self) -> PropertyContext:
        """A copy whose setup and household may be changed (e.g. a preview of an unsaved setup).

        Meters, contracts and temperatures stay shared: they are only read.
        """
        return replace(self, _stats=None, _lock=threading.Lock())

    def statistics(self, meter_key: str) -> MeterStatistics:
        if self._stats is None:
            return self._build(meter_key)
        stats = self._stats.get(meter_key)
        if stats is not None:
            return stats
        # one calibration per meter, also when the page asks for several things at once
        with self._lock:
            stats = self._stats.get(meter_key)
            if stats is None:
                stats = self._build(meter_key)
                self._stats[meter_key] = stats
            return stats

    def _build(self, meter_key: str) -> MeterStatistics:
        return MeterStatistics(
            self.meters, self.contracts, meter_key, self.today,
            temperatures=self.temperatures, normals=self.normals, setup=self.setup,
            excluded_days=self.excluded_days(meter_key), household=self.household, scenarios=self.scenarios,
        )


# (database, property, day, data generation) → context
_CACHE: OrderedDict[tuple[int, int, date, int], PropertyContext] = OrderedDict()
_CACHE_SIZE = 4
_CACHE_LOCK = threading.Lock()
_LOAD_LOCKS: dict[tuple[int, int, date], threading.Lock] = {}


def clear_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()


def load(session: Session, property_id: int, today: date | None = None) -> PropertyContext:
    """The context of a property, from the cache while nothing was written since it was loaded."""
    today = today or date.today()
    generation = data_generation()
    database = id(session.get_bind())
    key = (database, property_id, today, generation)
    with _CACHE_LOCK:
        lock = _LOAD_LOCKS.setdefault((database, property_id, today), threading.Lock())
    # several requests of one page arrive at once: load once, the others wait for it
    with lock:
        with _CACHE_LOCK:
            cached = _CACHE.get(key)
            if cached is not None:
                _CACHE.move_to_end(key)
        if cached is None:
            cached = _load(session, property_id, today)
            cached._stats = {}
            with _CACHE_LOCK:
                # the data may have changed while loading: then it is stored under the old number
                _CACHE[key] = cached
                _CACHE.move_to_end(key)
                while len(_CACHE) > _CACHE_SIZE:
                    _CACHE.popitem(last=False)
    prop = session.get(models.Property, property_id)
    # the row of this session (the cached one belongs to a closed session)
    return replace(cached, property=prop, _stats=cached._stats, _lock=cached._lock)


def _load(session: Session, property_id: int, today: date) -> PropertyContext:
    prop = session.get(models.Property, property_id)
    meters, contracts = repository.load_property_domain(session, property_id)
    first = session.scalar(
        select(func.min(models.Reading.at)).join(models.Meter).where(models.Meter.property_id == property_id)
    )
    # a year before the first reading: the days a contract ran before it are estimated with the weather
    start = first.date() - timedelta(days=366) if first else today - timedelta(days=365)
    end = date(today.year + 1, 12, 31)
    temperatures, normals = store.temperature_sets(session, prop, start, end, today) if prop else ({}, {})
    setup = Setup.from_dict(prop.setup if prop else None, prop.household_size if prop else None,
                            prop.living_area if prop else None)
    exceptions = list(session.scalars(
        select(models.ExceptionPeriod).where(models.ExceptionPeriod.property_id == property_id)
    ))
    household = scenarios = None
    if prop is not None and prop.setup:
        scenarios = store.weather_inputs(session, prop, today)
        household = parse_setup(prop.setup, prop.household_size, prop.living_area)
        household.set_measured(consumer_sensors.measured(session, property_id))
        household.set_climate(scenarios.climate_years())
        if not scenarios.measured and not scenarios.forecast:
            scenarios = None
    return PropertyContext(prop, meters, contracts, temperatures, normals, setup, exceptions, today, household, scenarios)
