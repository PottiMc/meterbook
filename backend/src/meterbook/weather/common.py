"""Types shared by the weather services."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from ..messages import Msg


class WeatherError(RuntimeError):
    pass


@dataclass(frozen=True)
class DayWeather:
    day: date
    t_mean: float
    t_min: float
    t_max: float
    sunshine_h: float | None
    kind: str  # historical | forecast
    solar_kwh_m2: float | None = None


def round_location(lat: float, lon: float) -> tuple[float, float]:
    """About 1 km precision."""
    return round(lat, 2), round(lon, 2)


def json_of(response) -> object:
    """The JSON body of a weather service answer; a web page instead (captive portal, maintenance) is a
    :class:`WeatherError` like an unreachable service."""
    try:
        return response.json()
    except ValueError as exc:
        error = "the answer is not JSON"
        raise WeatherError(Msg("weather.unreachable", f"Weather service not reachable: {error}", error=error)) from exc
