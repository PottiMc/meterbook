"""Database tables."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, Float, ForeignKey, Index, Integer, String, Table, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

meter_excluded_contract = Table(
    "meter_excluded_contract",
    Base.metadata,
    Column("meter_id", ForeignKey("meter.id", ondelete="CASCADE"), primary_key=True),
    Column("contract_id", ForeignKey("contract.id", ondelete="CASCADE"), primary_key=True),
)


class Property(Base):
    __tablename__ = "property"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    object_type: Mapped[str | None] = mapped_column(String(50))
    living_area: Mapped[float | None]
    household_size: Mapped[int | None]
    street: Mapped[str | None] = mapped_column(String(200))
    postal_code: Mapped[str | None] = mapped_column(String(20))
    locality: Mapped[str | None] = mapped_column(String(200))
    country: Mapped[str | None] = mapped_column(String(5))
    currency: Mapped[str] = mapped_column(String(5), default="EUR")
    source: Mapped[str | None] = mapped_column(String(50))
    source_key: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    latitude: Mapped[float | None]  # rounded to ~1 km, used for weather data
    longitude: Mapped[float | None]
    setup: Mapped[dict | None] = mapped_column(JSON)  # heating, hot water, PV, … (see domain/setup.py)
    temperature_source: Mapped[str] = mapped_column(String(20), default="service")  # service (legacy: dwd) | ha
    weather_provider: Mapped[str] = mapped_column(String(20), default="auto", server_default="auto")  # auto | dwd | open-meteo
    temperature_entity: Mapped[str | None] = mapped_column(String(200))
    # Home Assistant of this property: default (add-on / connection from the settings) | own | none
    ha_mode: Mapped[str | None] = mapped_column(String(10))
    ha_url: Mapped[str | None] = mapped_column(String(300))  # own instance only
    ha_token: Mapped[str | None] = mapped_column(Text)  # own instance only, never sent to the browser

    rooms: Mapped[list[Room]] = relationship(back_populates="property", cascade="all, delete-orphan")
    meters: Mapped[list[Meter]] = relationship(back_populates="property", cascade="all, delete-orphan")
    contracts: Mapped[list[Contract]] = relationship(back_populates="property", cascade="all, delete-orphan")


class Room(Base):
    __tablename__ = "room"

    id: Mapped[int] = mapped_column(primary_key=True)
    property_id: Mapped[int] = mapped_column(ForeignKey("property.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(100))
    area: Mapped[float | None]

    property: Mapped[Property] = relationship(back_populates="rooms")


class Meter(Base):
    __tablename__ = "meter"

    id: Mapped[int] = mapped_column(primary_key=True)
    property_id: Mapped[int] = mapped_column(ForeignKey("property.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(200))
    unit: Mapped[str] = mapped_column(String(20))
    direction: Mapped[str] = mapped_column(String(20), default="rising")
    energy_factor: Mapped[float] = mapped_column(Float, default=1.0)
    share: Mapped[float] = mapped_column(Float, default=1.0)
    successor_id: Mapped[int | None] = mapped_column(ForeignKey("meter.id", ondelete="SET NULL"))
    retired: Mapped[bool] = mapped_column(Boolean, default=False)
    seasonal: Mapped[bool] = mapped_column(Boolean, default=False)
    exclude_from_statistics: Mapped[bool] = mapped_column(Boolean, default=False)
    meter_number: Mapped[str | None] = mapped_column(String(100))
    market_location_id: Mapped[str | None] = mapped_column(String(100))
    barcode: Mapped[str | None] = mapped_column(Text)
    decimals: Mapped[int | None]
    room_id: Mapped[int | None] = mapped_column(ForeignKey("room.id", ondelete="SET NULL"))
    ha_entity_id: Mapped[str | None] = mapped_column(String(200))
    # reading reminder: None = installation default, 0 = off, else days without a reading until it is due
    reading_reminder_days: Mapped[int | None]
    # further reminders on fixed days of the year ("MM-DD", comma separated), e.g. the yearly reading on 12-31
    reading_reminder_dates: Mapped[str | None] = mapped_column(String(200))
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("meter.id", ondelete="SET NULL"))
    tariff: Mapped[str] = mapped_column(String(20), default="own")  # own | parent
    tariff_register: Mapped[str] = mapped_column(String(10), default="single")  # single | ht | nt
    formula: Mapped[str | None] = mapped_column(String(500))  # virtual meter
    costs_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    waste_water_exempt: Mapped[bool] = mapped_column(Boolean, default=False)  # garden meter
    allow_negative: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str | None] = mapped_column(Text)
    portal_url: Mapped[str | None] = mapped_column(String(500))
    temperature_dependent: Mapped[str] = mapped_column(String(10), default="auto")  # auto | yes | no
    expected_annual: Mapped[float | None] = mapped_column(Float)  # supplier's yearly figure (advance plan)
    source_key: Mapped[str | None] = mapped_column(String(100))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    property: Mapped[Property] = relationship(back_populates="meters")
    readings: Mapped[list[Reading]] = relationship(
        back_populates="meter", cascade="all, delete-orphan", order_by="Reading.at"
    )
    excluded_contracts: Mapped[list[Contract]] = relationship(secondary=meter_excluded_contract)


class Reading(Base):
    __tablename__ = "reading"
    # readings of one meter in time order (statistics, last value, neighbours of a new reading)
    __table_args__ = (Index("ix_reading_meter_at", "meter_id", "at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    meter_id: Mapped[int] = mapped_column(ForeignKey("meter.id", ondelete="CASCADE"), index=True)
    at: Mapped[datetime] = mapped_column(DateTime, index=True)
    value: Mapped[float]
    source: Mapped[str] = mapped_column(String(20), default="manual")  # manual | home_assistant | import
    status: Mapped[str] = mapped_column(String(20), default="valid")  # valid | review | rejected
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    meter: Mapped[Meter] = relationship(back_populates="readings")


class Contract(Base):
    __tablename__ = "contract"

    id: Mapped[int] = mapped_column(primary_key=True)
    property_id: Mapped[int] = mapped_column(ForeignKey("property.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(200))
    number: Mapped[str | None] = mapped_column(String(100))
    customer_number: Mapped[str | None] = mapped_column(String(100))
    start: Mapped[date | None] = mapped_column(Date)
    end: Mapped[date | None] = mapped_column(Date)
    cancellation_weeks: Mapped[int | None]
    reminder_days: Mapped[int | None]
    unit_price_ct: Mapped[float] = mapped_column(Float, default=0.0)
    unit_price_nt_ct: Mapped[float | None]
    unit_price_gross: Mapped[bool] = mapped_column(Boolean, default=True)
    base_price: Mapped[float] = mapped_column(Float, default=0.0)
    base_price_gross: Mapped[bool] = mapped_column(Boolean, default=True)
    base_price_period_months: Mapped[int] = mapped_column(Integer, default=12)
    meter_costs_yearly: Mapped[float] = mapped_column(Float, default=0.0)
    bonus_first_year: Mapped[float] = mapped_column(Float, default=0.0)
    bonus_percent: Mapped[float] = mapped_column(Float, default=0.0)
    bonus_once: Mapped[float] = mapped_column(Float, default=0.0)
    bonus_once_date: Mapped[date | None] = mapped_column(Date)
    tax_rate: Mapped[float] = mapped_column(Float, default=0.19)
    waste_water_price_ct: Mapped[float] = mapped_column(Float, default=0.0)
    waste_water_gross: Mapped[bool] = mapped_column(Boolean, default=True)
    waste_water_tax_rate: Mapped[float] = mapped_column(Float, default=0.0)
    waste_water_base_price: Mapped[float] = mapped_column(Float, default=0.0)
    advance_amount: Mapped[float] = mapped_column(Float, default=0.0)
    advance_period_months: Mapped[float] = mapped_column(Float, default=1.0)
    advance_day: Mapped[int] = mapped_column(Integer, default=1)
    advance_first_due: Mapped[date | None] = mapped_column(Date)
    advance_skip_months: Mapped[list | None] = mapped_column(JSON)
    # water: separate waste water advance; without an own period it follows the main advance's dates
    waste_water_advance_amount: Mapped[float] = mapped_column(Float, default=0.0)
    waste_water_advance_period_months: Mapped[float | None]
    waste_water_advance_day: Mapped[int | None]
    waste_water_advance_first_due: Mapped[date | None] = mapped_column(Date)
    cap_reduced_price_ct: Mapped[float | None]
    cap_contingent: Mapped[float | None]
    cap_start: Mapped[date | None] = mapped_column(Date)
    cap_end: Mapped[date | None] = mapped_column(Date)
    # unit of the unit price: None = the kind's usual one (kWh, meter unit for water); "meter", therm, kgal …
    price_unit: Mapped[str | None] = mapped_column(String(10))
    base_price_per_day: Mapped[bool] = mapped_column(Boolean, default=False)  # base and power price per day
    power_kw: Mapped[float | None]  # contracted / billed power
    power_price: Mapped[float] = mapped_column(Float, default=0.0)  # per kW and base price period
    credit_yearly: Mapped[float] = mapped_column(Float, default=0.0)  # recurring credit per year, gross
    waste_water_share: Mapped[float] = mapped_column(Float, default=1.0)  # share of the water billed as waste water
    price_tiers: Mapped[list | None] = mapped_column(JSON)  # [{"up_to": 30, "price_ct": 150}, …]
    tier_period: Mapped[str] = mapped_column(String(10), default="year")  # year | month
    register_prices: Mapped[dict | None] = mapped_column(JSON)  # {"r3": 25.1, …}: unit prices of rates 3–6
    feed_in_mode: Mapped[str] = mapped_column(String(20), default="tariff")  # tariff | net_metering
    notes: Mapped[str | None] = mapped_column(Text)
    source_key: Mapped[str | None] = mapped_column(String(100))

    property: Mapped[Property] = relationship(back_populates="contracts")
    price_changes: Mapped[list[ContractPriceChange]] = relationship(
        back_populates="contract", cascade="all, delete-orphan", order_by="ContractPriceChange.valid_from"
    )


class ContractPriceChange(Base):
    __tablename__ = "contract_price_change"

    id: Mapped[int] = mapped_column(primary_key=True)
    contract_id: Mapped[int] = mapped_column(ForeignKey("contract.id", ondelete="CASCADE"), index=True)
    valid_from: Mapped[date] = mapped_column(Date)
    unit_price_ct: Mapped[float | None]
    unit_price_nt_ct: Mapped[float | None]
    base_price: Mapped[float | None]
    waste_water_price_ct: Mapped[float | None]
    waste_water_base_price: Mapped[float | None]
    advance_amount: Mapped[float | None]
    tax_rate: Mapped[float | None]
    waste_water_advance_amount: Mapped[float | None]
    power_price: Mapped[float | None]
    credit_yearly: Mapped[float | None]
    register_prices: Mapped[dict | None] = mapped_column(JSON)  # only the rates that change

    contract: Mapped[Contract] = relationship(back_populates="price_changes")


class ExceptionPeriod(Base):
    """Marked period such as holiday or a burst pipe (excluded from comparisons later)."""

    __tablename__ = "exception_period"

    id: Mapped[int] = mapped_column(primary_key=True)
    property_id: Mapped[int] = mapped_column(ForeignKey("property.id", ondelete="CASCADE"), index=True)
    meter_id: Mapped[int | None] = mapped_column(ForeignKey("meter.id", ondelete="CASCADE"))
    start: Mapped[date] = mapped_column(Date)
    end: Mapped[date] = mapped_column(Date)
    label: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(30), default="other")  # holiday | damage | other


class WeatherDay(Base):
    """Daily outdoor temperature per property (measured, forecast or from the own sensor)."""

    __tablename__ = "weather_day"

    property_id: Mapped[int] = mapped_column(ForeignKey("property.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    source: Mapped[str] = mapped_column(String(20), primary_key=True)  # dwd | open-meteo | ha
    kind: Mapped[str] = mapped_column(String(20))  # historical | forecast
    t_mean: Mapped[float]
    t_min: Mapped[float | None]
    t_max: Mapped[float | None]
    sunshine_h: Mapped[float | None]
    solar_kwh_m2: Mapped[float | None]
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class ConsumerDay(Base):
    """Measured daily consumption of a household consumer from a Home Assistant sensor.

    Keyed by the sensor (not the consumer) so that renaming or reordering
    consumers keeps the values. ``value`` is in kWh (m³ for water consumers).
    """

    __tablename__ = "consumer_day"

    property_id: Mapped[int] = mapped_column(ForeignKey("property.id", ondelete="CASCADE"), primary_key=True)
    entity_id: Mapped[str] = mapped_column(String(200), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    value: Mapped[float]
    unit: Mapped[str] = mapped_column(String(10))  # kWh | m³
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class Setting(Base):
    __tablename__ = "setting"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str | None] = mapped_column(Text)


class SyncLog(Base):
    """One Home Assistant pull per meter and day."""

    __tablename__ = "sync_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    meter_id: Mapped[int] = mapped_column(ForeignKey("meter.id", ondelete="CASCADE"), index=True)
    target: Mapped[datetime] = mapped_column(DateTime)  # local time the value refers to (e.g. 20:00)
    entity_id: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20))  # ok | review | skipped | error
    raw_value: Mapped[str | None] = mapped_column(String(100))
    raw_unit: Mapped[str | None] = mapped_column(String(30))
    value: Mapped[float | None]
    message: Mapped[str | None] = mapped_column(Text)
    code: Mapped[str | None] = mapped_column(String(100))  # translation code of the message (meterbook.messages)
    params: Mapped[dict | None] = mapped_column(JSON)  # parameters of the message
    reading_id: Mapped[int | None] = mapped_column(ForeignKey("reading.id", ondelete="SET NULL"))


class ImportLog(Base):
    __tablename__ = "import_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    source: Mapped[str] = mapped_column(String(50))
    filename: Mapped[str | None] = mapped_column(String(300))
    archived_path: Mapped[str | None] = mapped_column(String(500))
    property_id: Mapped[int | None] = mapped_column(ForeignKey("property.id", ondelete="SET NULL"))
    summary: Mapped[dict | None] = mapped_column(JSON)
    warnings: Mapped[list | None] = mapped_column(JSON)
