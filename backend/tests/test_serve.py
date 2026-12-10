"""The production entry point ends with exit code 0 after a SIGTERM shutdown (Home Assistant shows
an app that ends otherwise with the state "error")."""

from __future__ import annotations

import asyncio
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from types import SimpleNamespace
from unittest import mock

import pytest
import uvicorn

from meterbook import serve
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


def test_a_running_background_job_does_not_hold_up_the_stop():
    release = threading.Event()
    started = threading.Event()

    def job():
        started.set()
        release.wait(30)

    class FakeServer:
        config = SimpleNamespace(get_loop_factory=lambda: None)

        async def serve(self):
            # like the scheduler: a job in a worker thread, still running when the server stops
            asyncio.get_running_loop().run_in_executor(None, job)
            await asyncio.to_thread(started.wait, 5)

    begin = time.monotonic()
    try:
        serve.run(FakeServer())
        assert time.monotonic() - begin < 5
        assert serve.busy_workers()
        assert not serve.wait_for_workers(0.1)
    finally:
        release.set()
    assert serve.wait_for_workers(5)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.mark.skipif(sys.platform == "win32", reason="SIGTERM ends a process on Windows without a shutdown")
def test_sigterm_ends_the_server_with_exit_code_0(tmp_path):
    port = _free_port()
    env = {**os.environ, "METERBOOK_DATA_DIR": str(tmp_path), "METERBOOK_HOST": "127.0.0.1",
           "METERBOOK_PORT": str(port), "METERBOOK_SCHEDULER": "0"}
    proc = subprocess.Popen([sys.executable, "-m", "meterbook.serve"], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        deadline = time.monotonic() + 30
        while True:
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1)
                break
            except OSError:
                assert proc.poll() is None, proc.stdout.read()
                assert time.monotonic() < deadline, "server did not start"
                time.sleep(0.2)
        proc.send_signal(signal.SIGTERM)
        code = proc.wait(timeout=20)
        output = proc.stdout.read()
    finally:
        if proc.poll() is None:
            proc.kill()
    assert code == 0, output
    assert "Meterbook stopped." in output
