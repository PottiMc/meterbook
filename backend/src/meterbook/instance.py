"""Name of this Meterbook instance in Home Assistant.

A second instance in the same Home Assistant (the beta add-on sets ``METERBOOK_INSTANCE=beta``)
must not write to the sensors, statistics and notifications of the stable one. Without the
variable everything keeps its usual name (``sensor.meterbook_…``, ``meterbook:…``).
"""

from __future__ import annotations

import os
import re


def instance() -> str:
    """Instance name from ``METERBOOK_INSTANCE`` in lower case, letters, digits and ``_`` only."""
    raw = os.environ.get("METERBOOK_INSTANCE", "").strip().lower()
    return re.sub(r"[^a-z0-9_]+", "_", raw).strip("_")


def ha_prefix() -> str:
    """Prefix of entity ids, statistic ids and notification ids: ``meterbook`` or ``meterbook_beta``."""
    name = instance()
    return f"meterbook_{name}" if name else "meterbook"


def display_name() -> str:
    """Name shown in Home Assistant: ``Meterbook`` or ``Meterbook Beta``."""
    name = instance()
    return f"Meterbook {name.replace('_', ' ').title()}" if name else "Meterbook"
