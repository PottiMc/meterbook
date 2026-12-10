"""How utilities are usually billed in a country: defaults and visible fields for a property.

A profile only suggests. It sets the defaults of new contracts (tax rates, price units, waste water
model) and decides which contract fields the app shows first; every field stays available, because
suppliers differ within a country. Calculations never read the profile.

Tax rates are the usual rates for households (state 2026) and change often: the app shows them as a
starting point to check against the bill. Countries without a profile get the generic one.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

# contract kinds as keys of the tax table; feed-in payouts to households are usually paid without VAT
TAX_KEYS = ("electricity", "electricity_feed_in", "heat_pump", "gas", "heat", "oil", "water", "waste_water", "other")


def _tax(energy: float, water: float, waste_water: float, *, gas: float | None = None, heat: float | None = None,
         oil: float | None = None, feed_in: float = 0.0) -> dict[str, float]:
    return {
        "electricity": energy, "electricity_feed_in": feed_in, "heat_pump": energy,
        "gas": energy if gas is None else gas, "heat": energy if heat is None else heat,
        "oil": energy if oil is None else oil, "water": water, "waste_water": waste_water, "other": energy,
    }


@dataclass(frozen=True)
class CountryProfile:
    code: str  # ISO 3166-1 alpha-2, "" for the generic profile
    currency: str
    tax: dict[str, float]
    # advance payments with a yearly settlement are the usual way to pay
    advances: bool = True
    # water: the waste water has an advance of its own (often a different body)
    waste_water_advance: bool = False
    # new-customer, instant and percentage bonuses are common
    bonuses: bool = False
    # a price cap with a relief quota existed (Germany, Austria, Netherlands, Poland 2023)
    price_cap: bool = False
    # waste water: volume (price per unit of fresh water) | fixed (yearly amount) | included (in the water price)
    waste_water: str = "volume"
    # share of the fresh water billed as waste water (England and Wales: usually 95 %)
    waste_water_share: float = 1.0
    gas_price_unit: str = "kWh"  # kWh | meter (per m³ / Smc) | therm
    heat_price_unit: str = "kWh"  # kWh | MWh
    water_unit: str = "m³"  # unit of new water meters
    gas_unit: str = "m³"  # unit of new gas meters
    water_price_unit: str | None = None  # None: per meter unit; e.g. kgal (per 1,000 gallons)
    base_price_period_months: int = 12  # how standing charges are usually quoted
    base_price_per_day: bool = False  # standing charge per day (United Kingdom, Spain)
    power_price: bool = False  # price per kW of contracted or peak power
    tiers: bool = False  # tiered unit prices (water, sometimes electricity)
    credit_yearly: bool = False  # a recurring yearly credit (Netherlands: energy tax reduction)
    feed_in: str = "tariff"  # tariff (fixed payout) | net_metering (credited at the electricity price)
    # names of the time-of-use rates, rate 1 first; empty: the app's generic names (peak, off-peak, …)
    registers: tuple[str, ...] = ()
    # what the supply point identifier is called: malo | zaehlpunkt | ean | mpan | pdl | pod | cups | ppe | esi | generic
    location_id: str = "generic"
    temperature: str = "C"  # C | F
    cancellation: bool = True  # notice periods matter (fixed-term contracts)

    def as_dict(self) -> dict:
        d = asdict(self)
        d["registers"] = list(self.registers)
        return d


GENERIC = CountryProfile("", "EUR", _tax(0.0, 0.0, 0.0), advances=True)

PROFILES: dict[str, CountryProfile] = {p.code: p for p in [
    CountryProfile(
        "DE", "EUR", _tax(0.19, 0.07, 0.0), waste_water_advance=True, bonuses=True, price_cap=True,
        registers=("HT", "NT"), location_id="malo",
    ),
    CountryProfile(
        "AT", "EUR", _tax(0.20, 0.10, 0.10), bonuses=True, price_cap=True, registers=("HT", "NT"),
        location_id="zaehlpunkt",
    ),
    CountryProfile("CH", "CHF", _tax(0.081, 0.026, 0.081), registers=("HT", "NT"), location_id="generic"),
    CountryProfile(
        "FR", "EUR", _tax(0.20, 0.055, 0.10),
        registers=("HP", "HC", "HP Blanc", "HC Blanc", "HP Rouge", "HC Rouge"), location_id="pdl",
    ),
    CountryProfile(
        "BE", "EUR", _tax(0.06, 0.06, 0.06, oil=0.21, heat=0.21), power_price=True, tiers=True, location_id="ean",
    ),
    CountryProfile(
        "NL", "EUR", _tax(0.21, 0.09, 0.0), bonuses=True, price_cap=True, waste_water="fixed",
        gas_price_unit="meter", base_price_period_months=1, credit_yearly=True, location_id="ean",
    ),
    CountryProfile(
        "GB", "GBP", _tax(0.05, 0.0, 0.0), waste_water_share=0.95, base_price_per_day=True, location_id="mpan",
        cancellation=False,
    ),
    CountryProfile(
        "IE", "EUR", _tax(0.09, 0.0, 0.0), advances=False, base_price_per_day=True, location_id="mpan",
    ),
    CountryProfile(
        "IT", "EUR", _tax(0.10, 0.10, 0.10, oil=0.22), advances=False, gas_price_unit="meter",
        power_price=True, tiers=True, registers=("F1", "F2", "F3"), location_id="pod",
    ),
    CountryProfile(
        "ES", "EUR", _tax(0.21, 0.10, 0.10), advances=False, base_price_per_day=True, power_price=True,
        tiers=True, registers=("P1", "P2", "P3"), location_id="cups",
    ),
    CountryProfile(
        "PT", "EUR", _tax(0.23, 0.06, 0.06), advances=False, base_price_per_day=True, power_price=True,
        tiers=True, location_id="cups",
    ),
    CountryProfile("PL", "PLN", _tax(0.23, 0.08, 0.08), price_cap=True, location_id="ppe"),
    CountryProfile("CZ", "CZK", _tax(0.21, 0.12, 0.12), location_id="ean"),
    CountryProfile("LU", "EUR", _tax(0.08, 0.03, 0.03), location_id="ean"),
    CountryProfile(
        "DK", "DKK", _tax(0.25, 0.25, 0.25), gas_price_unit="meter", heat_price_unit="MWh", location_id="generic",
    ),
    CountryProfile(
        "SE", "SEK", _tax(0.25, 0.25, 0.25), advances=False, waste_water="included", location_id="generic",
    ),
    CountryProfile("NO", "NOK", _tax(0.25, 0.25, 0.25), advances=False, location_id="generic"),
    CountryProfile("FI", "EUR", _tax(0.255, 0.255, 0.255), advances=False, location_id="generic"),
    CountryProfile(
        "US", "USD", _tax(0.0, 0.0, 0.0), advances=False, gas_price_unit="therm", water_unit="gal", gas_unit="ccf",
        water_price_unit="kgal", base_price_period_months=1, tiers=True, feed_in="net_metering",
        location_id="esi", temperature="F", cancellation=False,
    ),
    CountryProfile(
        "CA", "CAD", _tax(0.05, 0.0, 0.0), advances=False, base_price_period_months=1, tiers=True,
        feed_in="net_metering", location_id="generic", cancellation=False,
    ),
    CountryProfile(
        "AU", "AUD", _tax(0.10, 0.0, 0.0), advances=False, gas_price_unit="MJ", base_price_per_day=True,
        location_id="generic", cancellation=False,
    ),
]}


def profile_for(country: str | None) -> CountryProfile:
    """The profile of a country code (any case), the generic one for unknown or empty codes."""
    code = (country or "").strip().upper()
    if code == "UK":
        code = "GB"
    return PROFILES.get(code, GENERIC)


def tax_rate(country: str | None, kind: str, waste_water: bool = False) -> float:
    """Usual tax rate of a contract kind (``waste_water``: the waste water part of a water contract)."""
    tax = profile_for(country).tax
    if waste_water:
        return tax["waste_water"]
    if kind in ("water_cold", "water_hot"):
        return tax["water"]
    return tax.get(kind, tax["other"])


@dataclass(frozen=True)
class CountryList:
    profiles: list[dict] = field(default_factory=list)
    generic: dict = field(default_factory=dict)


def all_profiles() -> CountryList:
    return CountryList([p.as_dict() for p in PROFILES.values()], GENERIC.as_dict())
