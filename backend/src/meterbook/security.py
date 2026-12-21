"""Access rules for the HTTP server.

As a Home Assistant app Meterbook is reached only through ingress: Home Assistant checks the
login and the Supervisor's proxy (172.30.32.2) forwards the request. Other containers in the
app network could still reach port 8099 directly, past that login, so the app answers only
the ingress proxy and itself (`allowed_clients`). ``METERBOOK_ALLOWED_CLIENTS`` overrides the
list: addresses or networks separated by commas, ``*`` for everybody.

Further rules for every setup:

* Requests that change data must come from Meterbook's own pages (against cross-site request
  forgery): browsers mark others with ``Sec-Fetch-Site: cross-site``/``same-site`` or an ``Origin``
  of another host.
* The ``Host`` header must name Meterbook, against DNS rebinding (a foreign website whose name
  resolves to the machine Meterbook runs on would otherwise read its data): standalone, the server
  answers only ``localhost``, ``*.localhost`` and IP addresses (``127.0.0.1``, ``[::1]``,
  ``192.168.1.5``, any port). A host name (reverse proxy, NAS name, ``.local``) has to be listed in
  ``METERBOOK_ALLOWED_HOSTS`` (comma-separated; ``*`` turns the check off). As a Home Assistant app
  the check is off unless the variable is set: ingress passes on the browser's ``Host`` (the name
  Home Assistant is reached by), and only the ingress proxy may connect anyway.
* Request bodies are limited in size; responses carry security headers.
"""

from __future__ import annotations

import ipaddress
import json
import os
import time
from collections.abc import Iterable
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import HTTPException, UploadFile

from .messages import Msg

INGRESS_PROXY = "172.30.32.2"
LOCAL = ("127.0.0.1", "::1")
MAX_BODY_BYTES = 64 * 1024 * 1024
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
# reachable from anywhere: the Supervisor's watchdog and Docker's health check
OPEN_PATHS = frozenset({"/api/health"})

SECURITY_HEADERS = [
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"same-origin"),
    (
        b"content-security-policy",
        b"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
        b"font-src 'self' data:; connect-src 'self'; manifest-src 'self'; worker-src 'self'; object-src 'none'; "
        b"base-uri 'self'; form-action 'self'; frame-ancestors 'self'",
    ),
]

Network = ipaddress.IPv4Network | ipaddress.IPv6Network


def is_addon() -> bool:
    return bool(os.environ.get("SUPERVISOR_TOKEN"))


def _networks(items: Iterable[str]) -> list[Network]:
    return [ipaddress.ip_network(item.strip(), strict=False) for item in items if item.strip()]


def allowed_clients() -> list[Network] | None:
    """Networks allowed to talk to the server; None = everybody."""
    raw = os.environ.get("METERBOOK_ALLOWED_CLIENTS")
    if raw is not None:
        items = [i for i in raw.replace(";", ",").split(",") if i.strip()]
        return None if not items or any(i.strip() == "*" for i in items) else _networks(items)
    return _networks([INGRESS_PROXY, *LOCAL]) if is_addon() else None


def allowed_hosts() -> set[str] | None:
    """Host names the server answers besides :func:`local_host`; None = any host (no check).

    Standalone the default is the empty set: only ``localhost`` and IP addresses. As Home Assistant
    app no check by default (ingress passes the browser's ``Host`` on, see the module docstring).
    """
    raw = os.environ.get("METERBOOK_ALLOWED_HOSTS", "")
    hosts = {h.strip().lower().rstrip(".") for h in raw.split(",") if h.strip()}
    if "*" in hosts or (not hosts and is_addon()):
        return None
    return hosts


def local_host(name: str) -> bool:
    """Whether a host name cannot be a foreign website's: ``localhost``, ``*.localhost`` or an IP address.

    DNS rebinding needs a domain name of the attacker's; an IP address or ``localhost`` (which
    browsers resolve to the loopback address themselves) never is one.
    """
    if name == "localhost" or name.endswith(".localhost"):
        return True
    try:
        ipaddress.ip_address(name)
    except ValueError:
        return False
    return True


def _client_allowed(host: str | None, networks: list[Network]) -> bool:
    try:
        address = ipaddress.ip_address(host or "")
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    return any(address in net for net in networks)


def _hostname(value: str) -> str:
    """"example.com:8123" / "[::1]:8099" -> host name without port, lower case."""
    try:
        return (urlsplit(f"//{value}").hostname or "").lower()
    except ValueError:  # e.g. "[::1" or a port that is no number
        return ""


def cross_site(headers: dict[str, str]) -> bool:
    """Whether a browser sent this request from anywhere but Meterbook's own pages.

    ``Sec-Fetch-Site: same-site`` counts as foreign as well: that is another app on the same host
    (another port) or on a sibling subdomain, which may post forms just like a foreign site. The
    app's own requests are ``same-origin``; ``none`` is the user's own action (address bar).
    """
    site = headers.get("sec-fetch-site")
    if site is not None:
        return site not in ("same-origin", "none")
    origin = headers.get("origin")
    if origin is None:
        return False  # no browser, or a same-origin request of an old browser
    if origin == "null":
        return True
    origin_host = (urlsplit(origin).hostname or "").lower()
    own = {_hostname(headers.get("host", "")), _hostname(headers.get("x-forwarded-host", "").split(",")[0])}
    return origin_host not in own


class AccessGuard:
    """ASGI middleware applying the rules of this module."""

    def __init__(self, app, clients: list[Network] | None = None, hosts: set[str] | None = None,
                 max_body: int = MAX_BODY_BYTES):
        self.app = app
        self.clients = clients
        self.hosts = hosts
        self.max_body = max_body

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        path = scope.get("path", "")
        if path not in OPEN_PATHS:
            if self.clients is not None and not _client_allowed((scope.get("client") or (None,))[0], self.clients):
                await _deny(scope, send, 403, Msg("security.client_denied",
                                                  "Access only through Home Assistant (ingress)"))
                return
            if self.hosts is not None:
                host = _hostname(headers.get("host", "")).rstrip(".")
                if host not in self.hosts and not local_host(host):
                    await _deny(scope, send, 403, Msg(
                        "security.host_denied",
                        f"Host name “{host}” is not allowed. To reach Meterbook by this name, "
                        f"add it to METERBOOK_ALLOWED_HOSTS", host=host))
                    return
        if scope["type"] == "http":
            if scope["method"] not in SAFE_METHODS and cross_site(headers):
                await _deny(scope, send, 403, Msg("security.cross_site",
                                                  "Request from another website refused"))
                return
            length = headers.get("content-length")
            if length is not None and length.isdigit() and int(length) > self.max_body:
                await _deny(scope, send, 413, _too_large(self.max_body))
                return
            receive = _limited(receive, self.max_body)

        started = False

        async def send_with_headers(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                present = {k.lower() for k, _ in message.get("headers", [])}
                message = dict(message)
                message["headers"] = [*message.get("headers", []),
                                      *[(k, v) for k, v in SECURITY_HEADERS if k not in present]]
            await send(message)

        try:
            await self.app(scope, receive, send_with_headers if scope["type"] == "http" else send)
        except BodyTooLarge as exc:
            # read outside a route that turns it into a response
            if started:
                raise
            await _deny(scope, send, 413, exc.detail)


class BodyTooLarge(HTTPException):
    """The request body grew past the limit while it was read (sent in chunks, without Content-Length)."""


def _too_large(max_bytes: int) -> Msg:
    max_mb = max_bytes // 1_000_000
    return Msg("import.too_large", f"File too large (max. {max_mb} MB)", max_mb=max_mb)


def _limited(receive, max_bytes: int):
    """``receive`` that counts the body and raises :class:`BodyTooLarge` past ``max_bytes``."""
    size = 0

    async def limited_receive():
        nonlocal size
        message = await receive()
        if message["type"] == "http.request":
            size += len(message.get("body", b""))
            if size > max_bytes:
                raise BodyTooLarge(413, _too_large(max_bytes))
        return message

    return limited_receive


async def _deny(scope, send, status: int, msg: Msg) -> None:
    if scope["type"] == "websocket":
        await send({"type": "websocket.close", "code": 1008})
        return
    body = json.dumps({"detail": str(msg), "detail_code": msg.code, "detail_params": msg.params}).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                            *SECURITY_HEADERS]})
    await send({"type": "http.response.body", "body": body})


# --- uploads ----------------------------------------------------------------------------------------


async def read_upload(file: UploadFile, max_bytes: int) -> bytes:
    """The uploaded file, read in chunks; 413 as soon as it is larger than ``max_bytes``."""
    chunks: list[bytes] = []
    size = 0
    while chunk := await file.read(1024 * 1024):
        size += len(chunk)
        if size > max_bytes:
            raise HTTPException(413, Msg("import.too_large", f"File too large (max. {max_bytes // 1_000_000} MB)",
                                         max_mb=max_bytes // 1_000_000))
        chunks.append(chunk)
    return b"".join(chunks)


def remove_stale_previews(directory: Path, max_age_s: float = 24 * 3600, now: float | None = None) -> int:
    """Delete import previews nobody committed (``<token>.<ext>``) after a day.

    Imported files (``<token>.imported.<ext>``) are the import archive and stay.
    """
    if not directory.is_dir():
        return 0
    now = now or time.time()
    removed = 0
    for path in directory.iterdir():
        stem = path.name.split(".", 1)[0]
        if not path.is_file() or len(stem) != 32 or path.name.count(".") != 1:
            continue
        if now - path.stat().st_mtime > max_age_s:
            path.unlink(missing_ok=True)
            removed += 1
    return removed
