"""Minimal Home Assistant REST client.

Works in two setups:

* as Home Assistant app: ``SUPERVISOR_TOKEN`` is set by the Supervisor and
  the API is reachable at ``http://supervisor/core/api``;
* standalone: URL and long-lived access token from the settings.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import httpx

from ..messages import Msg

SUPERVISOR_URL = "http://supervisor/core"

# tests replace this with an httpx.MockTransport that simulates Home Assistant
DEFAULT_TRANSPORT: httpx.BaseTransport | None = None


class HAError(RuntimeError):
    """Raised with a :class:`~meterbook.messages.Msg`; ``str(exc)`` is its English fallback text."""


def _unreachable(exc: BaseException) -> HAError:
    return HAError(Msg("ha.unreachable", f"Home Assistant not reachable: {exc}", error=str(exc)))


def _unauthorized() -> HAError:
    return HAError(Msg("ha.unauthorized", "Home Assistant denies access (invalid token?)"))


@dataclass(frozen=True)
class StatePoint:
    at: datetime  # aware, UTC
    state: str
    attributes: dict[str, Any]


def supervisor_token() -> str | None:
    return os.environ.get("SUPERVISOR_TOKEN") or None


class HAClient:
    def __init__(self, base_url: str, token: str, transport: httpx.BaseTransport | None = None, timeout: float = 20):
        self.base_url = base_url.rstrip("/")
        self._client = httpx.Client(
            base_url=self.base_url,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            timeout=timeout,
            transport=transport or DEFAULT_TRANSPORT,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> HAClient:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        try:
            response = self._client.get(path, params=params)
        except httpx.HTTPError as exc:
            raise _unreachable(exc) from exc
        if response.status_code == 401:
            raise _unauthorized()
        if response.status_code == 404:
            raise HAError(Msg("ha.not_found", f"Not found: {path}", path=path))
        if response.status_code >= 400:
            raise HAError(Msg("ha.http_error", f"Home Assistant reports error {response.status_code}",
                              status=response.status_code))
        try:
            return response.json()
        except ValueError as exc:
            # a web page instead of the API: a proxy's login page, another app at this address
            raise _unreachable(ValueError(f"the answer of {path} is not JSON (is this the address of Home Assistant?)")) from exc

    def config(self) -> dict[str, Any]:
        return self._get("/api/config")

    def states(self) -> list[dict[str, Any]]:
        return self._get("/api/states")

    def state(self, entity_id: str) -> dict[str, Any]:
        return self._get(f"/api/states/{entity_id}")

    def history(self, entity_id: str, start: datetime, end: datetime) -> list[StatePoint]:
        """State changes between start and end (both aware); the first entry is the state at ``start``."""
        data = self._get(
            f"/api/history/period/{start.astimezone(timezone.utc).isoformat()}",
            params={
                "filter_entity_id": entity_id,
                "end_time": end.astimezone(timezone.utc).isoformat(),
                "significant_changes_only": "0",
            },
        )
        points: list[StatePoint] = []
        for row in (data[0] if data else []):
            changed = row.get("last_changed") or row.get("last_updated")
            if not changed:
                continue
            points.append(
                StatePoint(
                    at=datetime.fromisoformat(changed.replace("Z", "+00:00")),
                    state=str(row.get("state")),
                    attributes=row.get("attributes") or {},
                )
            )
        return points

    def _ws_url(self) -> str:
        url = self.base_url.replace("https://", "wss://").replace("http://", "ws://")
        return url + ("/websocket" if url.endswith("/core") else "/api/websocket")

    def ws_commands(self, commands: list[dict[str, Any]], timeout: float = 60) -> list[dict[str, Any]]:
        """Send commands over one WebSocket connection (after the login); the replies in the same order."""
        from websockets.exceptions import WebSocketException
        from websockets.sync.client import connect

        token = self._client.headers["Authorization"].removeprefix("Bearer ")
        replies: list[dict[str, Any]] = []
        try:
            with connect(self._ws_url(), open_timeout=15, close_timeout=5, max_size=50_000_000) as ws:
                json.loads(ws.recv(timeout))  # auth_required
                ws.send(json.dumps({"type": "auth", "access_token": token}))
                if json.loads(ws.recv(timeout)).get("type") != "auth_ok":
                    raise _unauthorized()
                for number, command in enumerate(commands, start=1):
                    ws.send(json.dumps({"id": number, **command}))
                    while True:  # skip events and pongs
                        reply = json.loads(ws.recv(timeout))
                        if reply.get("id") == number and reply.get("type") == "result":
                            break
                    replies.append(reply)
        except (OSError, TimeoutError, WebSocketException, ValueError) as exc:  # ValueError: no JSON
            raise _unreachable(exc) from exc
        return replies

    def statistics_daily(self, statistic_id: str, start: datetime, end: datetime,
                         types: tuple[str, ...] = ("mean", "min", "max")) -> list[dict[str, Any]]:
        """Long-term statistics per day via the WebSocket API; kept forever by the recorder.

        ``mean``/``min``/``max`` for measurements (temperature), ``change`` for
        cumulative sensors (state_class total/total_increasing): the consumption of each day.
        """
        return self.statistics_period(statistic_id, start, end, "day", types)

    def statistics_period(self, statistic_id: str, start: datetime, end: datetime, period: str,
                          types: tuple[str, ...]) -> list[dict[str, Any]]:
        """Long-term statistics per ``period`` (hour | day | week | month), oldest first.

        ``state`` of a cumulative sensor is its last value within the period (the meter reading at
        the period's end). Periods are aligned to Home Assistant's time zone.
        """
        reply = self.ws_commands([{
            "type": "recorder/statistics_during_period",
            "start_time": start.astimezone(timezone.utc).isoformat(),
            "end_time": end.astimezone(timezone.utc).isoformat(),
            "statistic_ids": [statistic_id], "period": period, "types": list(types),
        }], timeout=120)[0]
        if not reply.get("success"):
            error = reply.get("error", {}).get("message", "unknown")
            raise HAError(Msg("ha.statistics_unavailable", f"Statistics not available: {error}", error=error))
        return reply.get("result", {}).get(statistic_id, [])

    def statistics_metadata(self, statistic_id: str) -> dict[str, Any] | None:
        """Metadata of a long-term statistic (unit, has_sum, …), None if the recorder has none."""
        reply = self.ws_commands([{"type": "recorder/get_statistics_metadata",
                                   "statistic_ids": [statistic_id]}])[0]
        if not reply.get("success"):
            error = reply.get("error", {}).get("message", "unknown")
            raise HAError(Msg("ha.statistics_unavailable", f"Statistics not available: {error}", error=error))
        return next((m for m in reply.get("result") or [] if m.get("statistic_id") == statistic_id), None)

    def import_statistics(self, batches: list[tuple[dict[str, Any], list[dict[str, Any]]]]) -> list[dict[str, Any]]:
        """Write long-term statistics (``recorder/import_statistics``): (metadata, rows) per command.

        Rows with the start of an existing row replace it. Returns the replies (``success``, ``error``).
        """
        return self.ws_commands([{"type": "recorder/import_statistics", "metadata": meta, "stats": rows}
                                 for meta, rows in batches], timeout=120)

    def services(self) -> list[dict[str, Any]]:
        """``[{"domain": "notify", "services": {"mobile_app_phone": {...}, ...}}, ...]``"""
        return self._get("/api/services")

    def call_service(self, domain: str, service: str, data: dict[str, Any]) -> None:
        name = f"{domain}.{service}"
        try:
            response = self._client.post(f"/api/services/{domain}/{service}", json=data)
        except httpx.HTTPError as exc:
            raise _unreachable(exc) from exc
        if response.status_code == 401:
            raise _unauthorized()
        if response.status_code >= 400:
            raise HAError(Msg("ha.service_failed",
                              f"Service {name} could not be called ({response.status_code})",
                              service=name, status=response.status_code))

    def set_state(self, entity_id: str, state: Any, attributes: dict[str, Any]) -> None:
        try:
            response = self._client.post(f"/api/states/{entity_id}", json={"state": state, "attributes": attributes})
        except httpx.HTTPError as exc:
            raise _unreachable(exc) from exc
        if response.status_code >= 400:
            raise HAError(Msg("ha.set_state_failed",
                              f"Sensor {entity_id} could not be set ({response.status_code})",
                              entity_id=entity_id, status=response.status_code))
