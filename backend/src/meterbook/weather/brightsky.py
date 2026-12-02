"""Daily temperatures from the Deutscher Wetterdienst via Bright Sky (api.brightsky.dev).

Bright Sky returns hourly values (observations, current data and the MOSMIX
forecast for about ten days). Only the rounded location of a property is sent.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import httpx

from ..messages import Msg

BASE_URL = "https://api.brightsky.dev"
CHUNK_DAYS = 90

# tests replace this with an httpx.MockTransport
DEFAULT_TRANSPORT: httpx.BaseTransport | None = None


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


def fetch(lat: float, lon: float, start: date, end: date, tz: str = "Europe/Berlin") -> list[DayWeather]:
    lat, lon = round_location(lat, lon)
    hours: dict[date, list[dict]] = defaultdict(list)
    sources: dict[int, str] = {}
    with httpx.Client(base_url=BASE_URL, timeout=30, transport=DEFAULT_TRANSPORT,
                      headers={"User-Agent": "Meterbook (self-hosted meter app)"}) as client:
        chunk_start = start
        while chunk_start <= end:
            chunk_end = min(end, chunk_start + timedelta(days=CHUNK_DAYS - 1))
            try:
                response = client.get("/weather", params={
                    "lat": lat, "lon": lon, "date": chunk_start.isoformat(),
                    "last_date": (chunk_end + timedelta(days=1)).isoformat(), "tz": tz,
                })
            except httpx.HTTPError as exc:
                raise WeatherError(Msg("weather.unreachable", f"Weather service not reachable: {exc}",
                                       error=str(exc))) from exc
            if response.status_code == 404:
                chunk_start = chunk_end + timedelta(days=1)
                continue
            if response.status_code >= 400:
                raise WeatherError(Msg("weather.http_error", f"Weather service reports error {response.status_code}",
                                       status=response.status_code))
            data = response.json()
            for s in data.get("sources", []):
                sources[s["id"]] = s.get("observation_type", "historical")
            for row in data.get("weather", []):
                if row.get("temperature") is None:
                    continue
                ts = datetime.fromisoformat(row["timestamp"])
                d = ts.date()
                if start <= d <= end:
                    hours[d].append(row)
            chunk_start = chunk_end + timedelta(days=1)

    out: list[DayWeather] = []
    for d, rows in sorted(hours.items()):
        if len(rows) < 12:  # incomplete day (e.g. end of the forecast)
            continue
        temps = [r["temperature"] for r in rows]
        sun = [r.get("sunshine") for r in rows if r.get("sunshine") is not None]
        solar = [r.get("solar") for r in rows if r.get("solar") is not None]
        kinds = {sources.get(r.get("source_id"), "historical") for r in rows}
        kind = "forecast" if "forecast" in kinds else "historical"
        out.append(DayWeather(d, sum(temps) / len(temps), min(temps), max(temps),
                              round(sum(sun) / 60, 2) if sun else None, kind,
                              round(sum(solar), 3) if solar else None))
    return out
