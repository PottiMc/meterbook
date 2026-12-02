"""Old (German) identifiers and their English replacements.

Older versions used German words for the values of the household setup, the consumer keys of the
household model, the steps of the setup assistant, routes, Home Assistant sensor ids and CSV
columns. Some of them are stored in existing databases (``property.setup``, the ``onboarding``
setting) or may still be sent by an old browser tab. This module holds the complete old → new
tables and the functions that translate stored data:

* :func:`normalize_setup` – a stored or submitted setup dict (version 2, or the flat first version)
  with English values; used whenever a setup is parsed or saved.
* :func:`migrate_database` – run once at startup (``Database.create_all``): rewrites every stored
  setup and the onboarding step in place. Idempotent: English values are left alone.

Nothing here is used for new data; English values are the only ones the code writes.
"""

from __future__ import annotations

import copy
import json
from typing import Any

from sqlalchemy import Engine, text

# --- household setup values (field path → old → new) --------------------------------------------

HEATING_TYPE = {
    "wp_luft": "hp_air",
    "wp_sole": "hp_ground",
    "wp_wasser": "hp_water",
    "gas_brennwert": "gas_condensing",
    "gas_alt": "gas_old",
    "oel": "oil",
    "fernwaerme": "district",
    "strom_direkt": "electric_direct",
    "nachtspeicher": "night_storage",
}
HEATING_STANDARD = {
    "unsaniert": "unrenovated",
    "teilsaniert": "partly_renovated",
    "saniert": "renovated",
    "neubau_2002": "new_2002",
    "neubau_2016": "new_2016",
    "passivhaus": "passive_house",
}
HEATING_FLOW = {"fussboden": "underfloor", "heizkoerper": "radiator"}
HOT_WATER_TYPE = {
    "heizung": "heating",
    "waermepumpe": "heat_pump",
    "elektroboiler": "electric_boiler",
    "durchlauferhitzer": "instant_heater",
}
USAGE = {"sparsam": "low", "hoch": "high"}  # hot_water.usage, household.water_usage
SOLAR_COLLECTOR = {"flach": "flat", "roehre": "tube"}
HOUSEHOLD_PROFILE = {"sparsam": "low", "durchschnittlich": "average", "viele_geraete": "high"}
COOKING = {"strom": "electric"}
POOL_HEATING = {"keine": "none", "waermepumpe": "heat_pump", "elektrisch": "electric", "haus_wp": "house_heat_pump"}
CHARGING_DAYS = {"taeglich": "daily", "werktags": "weekdays", "wochenende": "weekends"}
COOLING_USAGE = {"selten": "rarely", "oft": "often"}
ORIENTATION = {  # pv.orientation, hot_water.solar_thermal.orientation
    "sued": "south",
    "suedost": "southeast",
    "suedwest": "southwest",
    "ost_west": "east_west",
    "ost": "east",
    "flach": "flat",
    "nord": "north",
}
OTHER_SEASON = {"ganzjaehrig": "all_year", "sommer": "summer", "werktags": "weekdays"}
OTHER_CARRIER = {"strom": "electricity", "wasser": "water", "waermepumpe": "heat_pump"}

# setup path → table (the same paths as ``household_api.ENUMS``)
SETUP_VALUES: dict[str, dict[str, str]] = {
    "heating.type": HEATING_TYPE,
    "heating.standard": HEATING_STANDARD,
    "heating.flow": HEATING_FLOW,
    "hot_water.type": HOT_WATER_TYPE,
    "hot_water.backup": HOT_WATER_TYPE,
    "hot_water.usage": USAGE,
    "hot_water.solar_thermal.collector": SOLAR_COLLECTOR,
    "hot_water.solar_thermal.orientation": ORIENTATION,
    "household.profile": HOUSEHOLD_PROFILE,
    "household.cooking": COOKING,
    "household.water_usage": USAGE,
    "pool.heating": POOL_HEATING,
    "ev.charging_days": CHARGING_DAYS,
    "cooling.usage": COOLING_USAGE,
    "pv.orientation": ORIENTATION,
    "other.season": OTHER_SEASON,
    "other.carrier": OTHER_CARRIER,
}

# --- consumer group / feature keys of the household model -------------------------------------
# ``heizung:0`` → ``heating:0``; the part after ":" (an index or an entry id) is kept.

CONSUMER_GROUP = {
    "haushalt": "household",
    "heizung": "heating",
    "wp_kuehlung": "hp_cooling",
    "klima": "air_conditioning",
    "warmwasser": "hot_water",
    "eauto": "ev",
    "weitere": "other",
    "unterzaehler": "submeter",
}
AUX_SUFFIX = {"~hilfsenergie": "~aux"}  # feature of a consumer's auxiliary energy (heat pump standby)

# --- property type (``property.object_type``) -------------------------------------------------------

OBJECT_TYPE = {
    "Einfamilienhaus": "detached",
    "Doppelhaushälfte": "semi_detached",
    "Reihenhaus": "terraced",
    "Wohnung": "apartment",
    "Mehrfamilienhaus": "multi_family",
    "Gewerbe": "commercial",
    # EHW+ codes
    "HOUSE": "detached",
    "APARTMENT": "apartment",
    "FLAT": "apartment",
}


def object_type(value: str | None) -> str | None:
    """English property type; unknown free text is kept as it is."""
    if not isinstance(value, str):
        return value
    return OBJECT_TYPE.get(value) or OBJECT_TYPE.get(value.upper(), value)

# --- setup assistant steps (stored in the ``onboarding`` setting) --------------------------------

ONBOARDING_STEP = {
    "objekt": "property",
    "heizung": "heating",
    "haushalt": "household",
    "zaehler": "meters",
    "abrechnung": "bills",
    "standort": "location",
    "fertig": "done",
}

# --- HTTP API paths (old path kept as a hidden alias) ---------------------------------------------

API_PATHS = {"/api/import/csv/vorlage": "/api/import/csv/template"}

# --- frontend routes (the frontend redirects the old paths, see frontend/src/App.tsx) ------------

ROUTES = {
    "/einrichtung": "/setup",
    "/auswertung": "/analysis",
    "/zaehler/:id/*": "/meters/:id/*",
    "/zaehler/:id/ablesungen": "/meters/:id/readings",
    "/zaehler/:id/einstellungen": "/meters/:id/settings",
    "/zaehler/:id/statistik": "/meters/:id",
    "/vertraege": "/contracts",
    "/vertraege/neu": "/contracts/new",
    "/vertraege/:id": "/contracts/:id",
    "/objekt": "/property",
    "/objekt/neu": "/property/new",
    "/ausnahmen": "/exceptions",
    "/raeume": "/exceptions",
    "/haustechnik": "/household",
    "/haushalt-technik": "/household",
    "/wetter": "/household#weather",
    "/mehr": "/more",
    "/pruefliste": "/review",
    "/einstellungen": "/settings",
}
# sections of the household page (URL hash): ``/haustechnik#heizung`` → ``/household#heating``
HOUSEHOLD_SECTIONS = {
    "haushalt": "household",
    "heizung": "heating",
    "warmwasser": "hot_water",
    "e-mobilitaet": "ev",
    "klima": "cooling",
    "weitere": "other",
    "wetter": "weather",
}
# other hash anchors: ``/objekt#zaehler`` → ``/property#meters`` …
HASH_ANCHORS = {
    "zaehler": "meters",
    "ausnahmen": "exceptions",
    "temperatur": "temperature",
    "waehrung": "currency",
    "sprache": "language",
}

# --- Home Assistant sensors pushed by Meterbook (entity id suffixes, fallback slugs) -------------

HA_ENTITY_SUFFIX = {
    "_zaehlerstand": "_reading",
    "_verbrauch_jahr": "_consumption_year",
    "_hochrechnung_jahr": "_projection_year",
    "_kosten_jahr": "_costs_year",
    "_kosten_hochrechnung": "_costs_projection",
    "_abschlag_saldo": "_advance_balance",
    "_empfohlener_abschlag": "_recommended_advance",
    "_pruefliste": "_review",
}
HA_SLUG_FALLBACK = {"zaehler": "meter", "objekt": "property"}

# --- CSV import columns (German headers stay accepted as aliases, see importers/csv_import.py) ---

CSV_COLUMNS = {
    "zaehler": "meter",
    "art": "kind",
    "einheit": "unit",
    "zeitpunkt": "timestamp",
    "stand": "value",
    "verbrauch": "consumption",
    "zaehlernummer": "number",
    "kommentar": "comment",
}


# -------------------------------------------------------------------------------------------------


def consumer_key(key: str) -> str:
    """English consumer/feature key: ``heizung:0~hilfsenergie`` → ``heating:0~aux``."""
    base, tilde, suffix = key.partition("~")
    head, sep, tail = base.partition(":")
    if tilde:
        suffix = AUX_SUFFIX.get(f"~{suffix}", f"~{suffix}")[1:]
    return CONSUMER_GROUP.get(head, head) + sep + tail + tilde + suffix


def _map(entry: Any, field: str, table: dict[str, str]) -> bool:
    if isinstance(entry, dict) and isinstance(entry.get(field), str) and entry[field] in table:
        entry[field] = table[entry[field]]
        return True
    return False


def _items(value: Any) -> list:
    """Entries of a list section (also a single dict, as very old data may have it)."""
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        return [value]
    return []


def normalize_setup(data: dict | None) -> tuple[dict | None, bool]:
    """(setup with English values, whether anything changed).

    Accepts every shape the parser takes: version 2 (lists of entries) and the flat first version
    (whose values were English from the start and only need ``version`` ≠ 2). The input is not
    modified; unknown values are kept as they are.
    """
    if not isinstance(data, dict):
        return data, False
    if data.get("version") != 2:
        return data, False  # first format: heat_pump | gas | … (already English)
    out = copy.deepcopy(data)
    changed = False
    household = out.get("household")
    changed |= _map(household, "profile", HOUSEHOLD_PROFILE)
    changed |= _map(household, "cooking", COOKING)
    changed |= _map(household, "water_usage", USAGE)
    for h in _items(out.get("heating")):
        changed |= _map(h, "type", HEATING_TYPE)
        changed |= _map(h, "standard", HEATING_STANDARD)
        changed |= _map(h, "flow", HEATING_FLOW)
    for w in _items(out.get("hot_water")):
        changed |= _map(w, "type", HOT_WATER_TYPE)
        changed |= _map(w, "backup", HOT_WATER_TYPE)
        changed |= _map(w, "usage", USAGE)
        st = w.get("solar_thermal") if isinstance(w, dict) else None
        changed |= _map(st, "collector", SOLAR_COLLECTOR)
        changed |= _map(st, "orientation", ORIENTATION)
    changed |= _map(out.get("pool"), "heating", POOL_HEATING)
    for ev in _items(out.get("ev")):
        changed |= _map(ev, "charging_days", CHARGING_DAYS)
    changed |= _map(out.get("cooling"), "usage", COOLING_USAGE)
    changed |= _map(out.get("pv"), "orientation", ORIENTATION)
    for o in _items(out.get("other")):
        changed |= _map(o, "season", OTHER_SEASON)
        changed |= _map(o, "carrier", OTHER_CARRIER)
    return (out, True) if changed else (data, False)


def english_setup(data: dict | None) -> dict | None:
    """:func:`normalize_setup` without the flag."""
    return normalize_setup(data)[0]


def onboarding_step(step: str | None) -> str | None:
    return ONBOARDING_STEP.get(step, step) if isinstance(step, str) else step


def migrate_database(engine: Engine) -> dict[str, int]:
    """Rewrite stored German identifiers (once at startup; idempotent). Returns the changed rows per kind."""
    counts = {"setup": 0, "onboarding": 0, "object_type": 0}
    with engine.begin() as conn:
        tables = {row[0] for row in conn.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='table'")} \
            if engine.dialect.name == "sqlite" else None
        if tables is None or "property" in tables:
            for prop_id, raw in conn.execute(text("SELECT id, object_type FROM property "
                                                  "WHERE object_type IS NOT NULL")).all():
                if object_type(raw) != raw:
                    conn.execute(text("UPDATE property SET object_type = :value WHERE id = :id"),
                                 {"value": object_type(raw), "id": prop_id})
                    counts["object_type"] += 1
            for prop_id, raw in conn.execute(text("SELECT id, setup FROM property WHERE setup IS NOT NULL")).all():
                data = json.loads(raw) if isinstance(raw, str) else raw
                new, changed = normalize_setup(data)
                if changed:
                    conn.execute(text("UPDATE property SET setup = :setup WHERE id = :id"),
                                 {"setup": json.dumps(new), "id": prop_id})
                    counts["setup"] += 1
        if tables is None or "setting" in tables:
            raw = conn.execute(text("SELECT value FROM setting WHERE key = 'onboarding'")).scalar()
            try:
                data = json.loads(raw) if raw else None
            except ValueError:
                data = None
            if isinstance(data, dict) and onboarding_step(data.get("step")) != data.get("step"):
                data["step"] = onboarding_step(data["step"])
                conn.execute(text("UPDATE setting SET value = :value WHERE key = 'onboarding'"),
                             {"value": json.dumps(data)})
                counts["onboarding"] += 1
    return counts
