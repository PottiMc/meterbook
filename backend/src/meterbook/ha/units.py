"""Explicit unit conversion between Home Assistant sensors and meters.

Mixing up units (litre vs m³, Wh vs kWh) is the most common bug class in
EHW+. Every value is converted here or rejected — never silently taken over.
The unit table lives in :mod:`meterbook.domain.units` (billing uses it too).
"""

from __future__ import annotations

from ..domain.units import convert, normalize as _normalize

__all__ = ["convert", "_normalize"]
