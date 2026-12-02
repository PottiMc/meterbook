"""Choice of the weather service per property.

``dwd``: Deutscher Wetterdienst via Bright Sky, station data, Germany only.
``open-meteo``: Open-Meteo, reanalysis and forecast models, worldwide.
``auto`` picks DWD for locations in Germany and Open-Meteo everywhere else.
"""

from __future__ import annotations

from datetime import date
from types import ModuleType

from .. import models
from . import brightsky, openmeteo
from .common import DayWeather

SERVICES: dict[str, ModuleType] = {"dwd": brightsky, "open-meteo": openmeteo}
SETTINGS = ("auto", *SERVICES)
LABELS = {"dwd": "Deutscher Wetterdienst", "open-meteo": "Open-Meteo"}

# Germany's border, coarse (lon, lat). Near the border both services deliver
# good data, so a few kilometres of error do not matter.
_GERMANY = [
    (6.55, 53.62), (8.25, 55.10), (8.65, 54.91), (9.45, 54.84), (10.00, 54.88), (11.30, 54.58),
    (12.00, 54.52), (13.10, 54.75), (13.70, 54.65), (14.30, 54.10), (14.21, 53.95), (14.28, 53.70),
    (14.42, 53.30), (14.38, 53.05), (14.13, 52.85), (14.64, 52.57), (14.53, 52.30), (14.73, 51.95),
    (14.73, 51.55), (15.04, 51.27), (15.01, 51.12), (14.82, 50.87), (14.30, 51.06), (14.20, 50.87), (13.85, 50.73),
    (13.50, 50.63), (13.00, 50.43), (12.55, 50.40), (12.32, 50.25), (12.10, 50.30), (12.10, 50.05),
    (12.45, 49.70), (12.85, 49.33), (13.84, 48.77), (13.73, 48.52), (13.46, 48.57), (13.03, 48.27),
    (12.76, 48.12), (12.95, 47.94), (13.00, 47.80), (13.08, 47.65), (12.95, 47.47), (12.47, 47.67),
    (12.20, 47.62), (11.62, 47.59), (11.25, 47.40), (10.98, 47.39), (10.70, 47.53), (10.45, 47.50),
    (10.18, 47.27), (9.97, 47.55), (9.55, 47.53), (9.18, 47.65), (8.80, 47.72), (8.60, 47.80),
    (8.60, 47.60), (8.22, 47.61), (7.59, 47.59), (7.53, 47.70), (7.57, 48.05), (7.80, 48.58),
    (8.22, 48.97), (7.63, 49.06), (7.30, 49.12), (7.05, 49.12), (6.73, 49.16), (6.70, 49.24),
    (6.36, 49.47), (6.50, 49.72), (6.47, 49.82), (6.13, 50.13), (6.40, 50.32), (6.18, 50.55),
    (6.12, 50.62), (6.02, 50.75), (5.87, 51.05), (6.08, 51.17), (6.22, 51.40), (6.10, 51.65),
    (5.95, 51.80), (6.40, 51.85), (6.75, 51.90), (7.05, 52.22), (7.07, 52.40), (6.70, 52.55),
    (7.07, 52.65), (7.05, 52.85), (7.20, 53.10), (7.20, 53.25),
]


def in_germany(lat: float, lon: float) -> bool:
    inside = False
    j = len(_GERMANY) - 1
    for i, (xi, yi) in enumerate(_GERMANY):
        xj, yj = _GERMANY[j]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def service_for(prop: models.Property) -> str:
    """The weather service used for the property (``dwd`` or ``open-meteo``)."""
    setting = prop.weather_provider or "auto"
    if setting in SERVICES:
        return setting
    if prop.latitude is not None and prop.longitude is not None and not in_germany(prop.latitude, prop.longitude):
        return "open-meteo"
    return "dwd"


def fetch(service: str, lat: float, lon: float, start: date, end: date) -> list[DayWeather]:
    return SERVICES[service].fetch(lat, lon, start, end)


def refresh_days(service: str) -> int:
    """Recent days that are fetched again on every refresh."""
    return SERVICES[service].REFRESH_DAYS
