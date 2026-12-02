"""Explicit unit conversion between Home Assistant sensors and meters.

Mixing up units (litre vs m³, Wh vs kWh) is the most common bug class in
EHW+. Every value is converted here or rejected — never silently taken over.
"""

from __future__ import annotations

# factor to the base unit of each group
_GROUPS: dict[str, dict[str, float]] = {
    "energy": {"wh": 0.001, "kwh": 1.0, "mwh": 1000.0, "gwh": 1_000_000.0, "mj": 1 / 3.6, "gj": 1000 / 3.6},
    "volume": {"l": 0.001, "liter": 0.001, "litre": 0.001, "m³": 1.0, "m3": 1.0, "ft³": 0.0283168, "ccf": 2.83168},
}


def _normalize(unit: str | None) -> str:
    return (unit or "").strip().lower().replace("^3", "³")


def _group(unit: str) -> tuple[str, float] | None:
    for name, units in _GROUPS.items():
        if unit in units:
            return name, units[unit]
    return None


def convert(value: float, from_unit: str | None, to_unit: str | None) -> float | None:
    """Convert ``value`` or return ``None`` if the units are not compatible."""
    src, dst = _normalize(from_unit), _normalize(to_unit)
    if src == dst:
        return value
    a, b = _group(src), _group(dst)
    if a is None or b is None or a[0] != b[0]:
        return None
    return value * a[1] / b[1]
