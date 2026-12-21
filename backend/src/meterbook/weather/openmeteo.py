"""Daily weather worldwide from Open-Meteo (open-meteo.com).

Past days come from the Historical Weather API (reanalysis: ERA5, ERA5-Land and
ECMWF IFS, back to 1940), the last days and the forecast from the Forecast API.
Both return daily values directly. Only the rounded location of a property is
sent; no API key is needed for non-commercial use. Data licence: CC BY 4.0.
"""

from __future__ import annotations

from datetime import date, timedelta

import httpx

from ..messages import Msg
from .common import DayWeather, WeatherError, json_of, round_location

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
DAILY = "temperature_2m_mean,temperature_2m_min,temperature_2m_max,sunshine_duration,shortwave_radiation_sum"
CHUNK_DAYS = 366
PAST_DAYS = 10  # days before today taken from the Forecast API where the archive has no values yet
FORECAST_DAYS = 16  # maximum of the Forecast API
# The archive fills the last days from forecast models first and replaces them
# with reanalysis data within about a week, so these days are fetched again.
REFRESH_DAYS = 7

# tests replace this with an httpx.MockTransport
DEFAULT_TRANSPORT: httpx.BaseTransport | None = None


def _get(client: httpx.Client, url: str, params: dict) -> dict:
    try:
        response = client.get(url, params=params)
    except httpx.HTTPError as exc:
        raise WeatherError(Msg("weather.unreachable", f"Weather service not reachable: {exc}",
                               error=str(exc))) from exc
    if response.status_code >= 400:
        try:
            reason = response.json().get("reason")
        except ValueError:
            reason = None
        raise WeatherError(Msg("weather.http_error", f"Weather service reports error {response.status_code}"
                               + (f": {reason}" if reason else ""), status=response.status_code))
    return json_of(response)


def _days(data: dict) -> dict[date, tuple]:
    daily = data.get("daily") or {}
    columns = [daily.get(k) or [] for k in DAILY.split(",")]
    out: dict[date, tuple] = {}
    for i, raw_day in enumerate(daily.get("time") or []):
        values = tuple(col[i] if i < len(col) else None for col in columns)
        if values[0] is not None:
            out[date.fromisoformat(raw_day)] = values
    return out


def fetch(lat: float, lon: float, start: date, end: date, today: date | None = None) -> list[DayWeather]:
    """Daily weather for [start, end] in the local time zone of the location."""
    lat, lon = round_location(lat, lon)
    today = today or date.today()
    base = {"latitude": lat, "longitude": lon, "daily": DAILY, "timezone": "auto"}
    values: dict[date, tuple] = {}
    with httpx.Client(timeout=60, transport=DEFAULT_TRANSPORT,
                      headers={"User-Agent": "Meterbook (self-hosted meter app)"}) as client:
        archive_end = min(end, today - timedelta(days=1))
        chunk_start = start
        while chunk_start <= archive_end:
            chunk_end = min(archive_end, chunk_start + timedelta(days=CHUNK_DAYS - 1))
            values.update(_days(_get(client, ARCHIVE_URL, {
                **base, "start_date": chunk_start.isoformat(), "end_date": chunk_end.isoformat()})))
            chunk_start = chunk_end + timedelta(days=1)
        if end >= today - timedelta(days=PAST_DAYS):
            recent = _days(_get(client, FORECAST_URL, {**base, "past_days": PAST_DAYS,
                                                       "forecast_days": FORECAST_DAYS}))
            for d, v in recent.items():
                if d >= today or d not in values:  # the archive wins for past days
                    values[d] = v

    out: list[DayWeather] = []
    for d, (t_mean, t_min, t_max, sunshine_s, radiation_mj) in sorted(values.items()):
        if not start <= d <= end:
            continue
        out.append(DayWeather(
            d, t_mean, t_mean if t_min is None else t_min, t_mean if t_max is None else t_max,
            round(sunshine_s / 3600, 2) if sunshine_s is not None else None,
            "historical" if d < today else "forecast",
            round(radiation_mj / 3.6, 3) if radiation_mj is not None else None,  # MJ/m² → kWh/m²
        ))
    return out
