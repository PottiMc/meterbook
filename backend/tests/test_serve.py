"""The production entry point ends with exit code 0 after a SIGTERM shutdown."""

from __future__ import annotations

import signal
from unittest import mock

import uvicorn

from meterbook.serve import Server


def test_captured_signal_is_not_raised_again():
    server = Server(uvicorn.Config("meterbook.main:create_app", factory=True))
    with mock.patch("uvicorn.server.signal.raise_signal") as raise_signal, mock.patch("uvicorn.server.signal.signal"):
        with server.capture_signals():
            server._captured_signals.append(signal.SIGTERM)
    raise_signal.assert_not_called()


def test_plain_uvicorn_would_raise_it_again():
    """Guards the workaround: if uvicorn stops re-raising, this test tells us to drop it."""
    server = uvicorn.Server(uvicorn.Config("meterbook.main:create_app", factory=True))
    with mock.patch("uvicorn.server.signal.raise_signal") as raise_signal, mock.patch("uvicorn.server.signal.signal"):
        with server.capture_signals():
            server._captured_signals.append(signal.SIGTERM)
    raise_signal.assert_called_once_with(signal.SIGTERM)
