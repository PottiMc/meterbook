"""Conversion between database rows and domain objects, plus import persistence."""

from __future__ import annotations

import dataclasses

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from . import models
from .domain import model as dm
from .importers.ehwplus import ImportResult


def to_domain_meter(row: models.Meter, include_review: bool = False,
                    readings: list[dm.Reading] | None = None) -> dm.Meter:
    """``readings``: already loaded valid readings (else they are taken from ``row.readings``)."""
    statuses = {"valid", "review"} if include_review else {"valid"}
    if readings is None:
        readings = [dm.Reading(at=r.at, value=r.value) for r in row.readings if r.status in statuses]
    return dm.Meter(
        key=str(row.id),
        kind=dm.MeterKind(row.kind),
        name=row.name,
        unit=row.unit,
        readings=readings,
        direction=dm.Direction(row.direction),
        energy_factor=row.energy_factor,
        share=row.share,
        successor_key=str(row.successor_id) if row.successor_id else None,
        retired=row.retired,
        seasonal=row.seasonal,
        exclude_from_statistics=row.exclude_from_statistics,
        meter_number=row.meter_number,
        decimals=row.decimals,
        excluded_contracts={str(c.id) for c in row.excluded_contracts},
        parent_key=str(row.parent_id) if row.parent_id else None,
        tariff=dm.Tariff(row.tariff or "own"),
        register=dm.Register(row.tariff_register or "single"),
        formula=row.formula or None,
        costs_enabled=row.costs_enabled if row.costs_enabled is not None else True,
        waste_water_exempt=bool(row.waste_water_exempt),
        allow_negative=bool(row.allow_negative),
        room_key=str(row.room_id) if row.room_id else None,
        temperature_dependent=row.temperature_dependent or "auto",
        expected_annual=row.expected_annual or None,
    )


def to_domain_contract(row: models.Contract) -> dm.Contract:
    cap = None
    if row.cap_reduced_price_ct is not None and row.cap_contingent and row.cap_start and row.cap_end:
        cap = dm.PriceCap(row.cap_reduced_price_ct, row.cap_contingent, row.cap_start, row.cap_end)
    return dm.Contract(
        kind=dm.MeterKind(row.kind),
        name=row.name,
        key=str(row.id),
        start=row.start,
        end=row.end,
        number=row.number,
        customer_number=row.customer_number,
        cancellation_weeks=row.cancellation_weeks,
        unit_price_ct=row.unit_price_ct,
        unit_price_gross=row.unit_price_gross,
        base_price=row.base_price,
        base_price_gross=row.base_price_gross,
        base_price_period_months=row.base_price_period_months,
        meter_costs_yearly=row.meter_costs_yearly,
        bonus_first_year=row.bonus_first_year,
        tax_rate=row.tax_rate,
        waste_water_price_ct=row.waste_water_price_ct,
        waste_water_gross=row.waste_water_gross,
        waste_water_tax_rate=row.waste_water_tax_rate,
        advance_amount=row.advance_amount,
        advance_period_months=row.advance_period_months,
        advance_day=row.advance_day,
        advance_first_due=row.advance_first_due,
        advance_skip_months=tuple(row.advance_skip_months or ()),
        waste_water_advance_amount=row.waste_water_advance_amount or 0.0,
        waste_water_advance_period_months=row.waste_water_advance_period_months,
        waste_water_advance_day=row.waste_water_advance_day,
        waste_water_advance_first_due=row.waste_water_advance_first_due,
        price_cap=cap,
        unit_price_nt_ct=row.unit_price_nt_ct,
        bonus_percent=row.bonus_percent or 0.0,
        bonus_once=row.bonus_once or 0.0,
        bonus_once_date=row.bonus_once_date,
        waste_water_base_price=row.waste_water_base_price or 0.0,
        price_changes=tuple(
            dm.PriceChange(
                p.valid_from, p.unit_price_ct, p.unit_price_nt_ct, p.base_price,
                p.waste_water_price_ct, p.waste_water_base_price, p.advance_amount, p.tax_rate,
                p.waste_water_advance_amount, p.power_price, p.credit_yearly,
                _register_prices(p.register_prices) if p.register_prices else None,
            )
            for p in row.price_changes
        ),
        price_unit=row.price_unit or None,
        base_price_per_day=bool(row.base_price_per_day),
        power_kw=row.power_kw,
        power_price=row.power_price or 0.0,
        credit_yearly=row.credit_yearly or 0.0,
        waste_water_share=1.0 if row.waste_water_share is None else row.waste_water_share,
        price_tiers=tuple(
            dm.PriceTier(float(t["up_to"]), float(t["price_ct"]))
            for t in (row.price_tiers or []) if t.get("up_to") is not None and t.get("price_ct") is not None
        ),
        tier_period=row.tier_period or "year",
        register_prices=_register_prices(row.register_prices),
        feed_in_mode=row.feed_in_mode or "tariff",
    )


def _register_prices(raw: dict | None) -> tuple[tuple[str, float], ...]:
    return tuple(sorted((k, float(v)) for k, v in (raw or {}).items() if k in dm.EXTRA_REGISTERS and v is not None))


def with_net_metering(contracts: list[dm.Contract]) -> list[dm.Contract]:
    """Give net-metered feed-in contracts the electricity contracts whose price they credit."""
    electricity = tuple(c for c in contracts if c.kind == dm.MeterKind.ELECTRICITY)
    return [
        dataclasses.replace(c, net_metering_contracts=electricity)
        if c.kind == dm.MeterKind.ELECTRICITY_FEED_IN and c.feed_in_mode == "net_metering" else c
        for c in contracts
    ]


def load_property_domain(session: Session, property_id: int) -> tuple[list[dm.Meter], list[dm.Contract]]:
    meters = session.scalars(
        select(models.Meter)
        .where(models.Meter.property_id == property_id)
        .options(selectinload(models.Meter.excluded_contracts))
    ).all()
    # plain rows instead of ORM objects: years of daily readings load several times faster
    readings: dict[int, list[dm.Reading]] = {m.id: [] for m in meters}
    rows = session.execute(
        select(models.Reading.meter_id, models.Reading.at, models.Reading.value)
        .join(models.Meter)
        .where(models.Meter.property_id == property_id, models.Reading.status == "valid")
        .order_by(models.Reading.meter_id, models.Reading.at, models.Reading.id)
    )
    for meter_id, at, value in rows:
        readings[meter_id].append(dm.Reading(at=at, value=value))
    contracts = session.scalars(
        select(models.Contract)
        .where(models.Contract.property_id == property_id)
        .options(selectinload(models.Contract.price_changes))
    ).all()
    return ([to_domain_meter(m, readings=readings[m.id]) for m in meters],
            with_net_metering([to_domain_contract(c) for c in contracts]))


def save_import(session: Session, result: ImportResult, source: str = "ehwplus") -> models.Property:
    p = result.property
    prop = models.Property(
        title=p.title,
        object_type=p.object_type,
        living_area=p.living_area,
        household_size=p.household_size,
        street=p.street,
        postal_code=p.postal_code,
        locality=p.locality,
        country=p.country,
        currency=p.currency,
        source=source,
        source_key=p.source_id,
    )
    prop.rooms = [models.Room(name=name) for name in p.rooms if name]
    session.add(prop)
    meter_rows = _add_rows(prop, result.contracts, result.meters, {}, start_order=0)
    session.flush()
    _link_meters(result, meter_rows)
    session.flush()
    return prop


def _add_rows(
    prop: models.Property,
    contracts: list,
    meters: list,
    existing_contracts: dict[str, models.Contract],
    start_order: int,
) -> dict[str, models.Meter]:
    contract_rows: dict[str, models.Contract] = dict(existing_contracts)
    for c in contracts:
        cap = c.price_cap
        row = models.Contract(
            kind=c.kind.value,
            name=c.name,
            number=c.number,
            customer_number=c.customer_number,
            start=c.start,
            end=c.end,
            cancellation_weeks=c.cancellation_weeks,
            unit_price_ct=c.unit_price_ct,
            unit_price_gross=c.unit_price_gross,
            base_price=c.base_price,
            base_price_gross=c.base_price_gross,
            base_price_period_months=c.base_price_period_months,
            meter_costs_yearly=c.meter_costs_yearly,
            bonus_first_year=c.bonus_first_year,
            tax_rate=c.tax_rate,
            waste_water_price_ct=c.waste_water_price_ct,
            waste_water_gross=c.waste_water_gross,
            waste_water_tax_rate=c.waste_water_tax_rate,
            advance_amount=c.advance_amount,
            advance_period_months=c.advance_period_months,
            advance_day=c.advance_day,
            advance_first_due=c.advance_first_due,
            cap_reduced_price_ct=cap.reduced_price_ct if cap else None,
            cap_contingent=cap.contingent if cap else None,
            cap_start=cap.start if cap else None,
            cap_end=cap.end if cap else None,
            source_key=c.key,
        )
        prop.contracts.append(row)
        contract_rows[c.key] = row

    meter_rows: dict[str, models.Meter] = {}
    for order, m in enumerate(meters, start=start_order):
        row = models.Meter(
            kind=m.kind.value,
            name=m.name,
            unit=m.unit,
            direction=m.direction.value,
            energy_factor=m.energy_factor,
            share=m.share,
            retired=m.retired,
            seasonal=m.seasonal,
            exclude_from_statistics=m.exclude_from_statistics,
            meter_number=m.meter_number,
            decimals=m.decimals,
            source_key=m.key,
            sort_order=order,
            tariff=m.tariff.value,
        )
        row.readings = [models.Reading(at=r.at, value=r.value, source="import") for r in m.readings]
        row.excluded_contracts = [contract_rows[k] for k in m.excluded_contracts if k in contract_rows]
        prop.meters.append(row)
        meter_rows[m.key] = row
    return meter_rows


def _link_meters(result: ImportResult, meter_rows: dict[str, models.Meter]) -> None:
    for m in result.meters:
        row = meter_rows.get(m.key)
        if row is None:
            continue
        if m.successor_key and m.successor_key in meter_rows and row.successor_id is None:
            row.successor_id = meter_rows[m.successor_key].id
        if m.parent_key and m.parent_key in meter_rows and row.parent_id is None:
            row.parent_id = meter_rows[m.parent_key].id


def find_import_target(session: Session, result: ImportResult, source: str = "ehwplus") -> models.Property | None:
    if not result.property.source_id:
        return None
    return session.scalars(
        select(models.Property).where(
            models.Property.source == source, models.Property.source_key == result.property.source_id
        )
    ).first()


def merge_import(session: Session, prop: models.Property, result: ImportResult, dry_run: bool = False) -> dict[str, int]:
    """Add what is new in a later export: meters, readings, contracts.

    Existing meters and contracts (matched by their EHW+ id) are left as they
    are, so changes made in Meterbook survive. A reading is new if no reading
    with the same time and value exists on that meter.
    """
    meters_by_key = {m.source_key: m for m in prop.meters if m.source_key}
    contracts_by_key = {c.source_key: c for c in prop.contracts if c.source_key}
    stats = {"new_meters": 0, "new_readings": 0, "new_contracts": 0}

    for c in result.contracts:
        if c.key and c.key not in contracts_by_key:
            stats["new_contracts"] += 1
    for m in result.meters:
        row = meters_by_key.get(m.key)
        if row is None:
            stats["new_meters"] += 1
            stats["new_readings"] += len(m.readings)
            continue
        existing = {(r.at, round(r.value, 6)) for r in row.readings}
        stats["new_readings"] += sum(1 for r in m.readings if (r.at, round(r.value, 6)) not in existing)
    if dry_run:
        return stats

    new_contracts = [c for c in result.contracts if c.key and c.key not in contracts_by_key]
    new_meters = [m for m in result.meters if m.key not in meters_by_key]
    for m in result.meters:
        row = meters_by_key.get(m.key)
        if row is None:
            continue
        existing = {(r.at, round(r.value, 6)) for r in row.readings}
        for r in m.readings:
            if (r.at, round(r.value, 6)) not in existing:
                row.readings.append(models.Reading(at=r.at, value=r.value, source="import"))
    added = _add_rows(prop, new_contracts, new_meters, contracts_by_key, start_order=len(prop.meters))
    session.flush()
    _link_meters(result, meters_by_key | added)
    session.flush()
    return stats
