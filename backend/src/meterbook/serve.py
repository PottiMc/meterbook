"""Production entry point: run Meterbook under uvicorn (``python -m meterbook.serve``).

uvicorn shuts down gracefully on SIGTERM, but then raises the signal again so the process ends
as "killed by SIGTERM" (exit code 143). Home Assistant's Supervisor reports that as an app that
does not handle SIGTERM. After a graceful shutdown this entry point exits with code 0 instead.
"""

from __future__ import annotations

import contextlib
import os
import sys
from collections.abc import Generator

import uvicorn


class Server(uvicorn.Server):
    """uvicorn server that does not re-raise the signal it shut down for."""

    @contextlib.contextmanager
    def capture_signals(self) -> Generator[None, None, None]:
        with super().capture_signals():
            try:
                yield
            finally:
                # the shutdown is complete: forget the signal instead of re-raising it
                captured = getattr(self, "_captured_signals", None)
                if isinstance(captured, list):
                    captured.clear()


def main() -> None:
    config = uvicorn.Config(
        "meterbook.main:create_app",
        factory=True,
        host=os.environ.get("METERBOOK_HOST", "0.0.0.0"),
        port=int(os.environ.get("METERBOOK_PORT", "8099")),
    )
    server = Server(config)
    server.run()
    if not server.started:
        sys.exit(3)  # uvicorn's code for a failed startup


if __name__ == "__main__":
    main()
