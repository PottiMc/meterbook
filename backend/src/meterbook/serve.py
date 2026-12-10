"""Production entry point: run Meterbook under uvicorn (``python -m meterbook.serve``).

Home Assistant's Supervisor stops an app with SIGTERM (on stop, restart and update) and kills it
when it has not ended within the ``timeout`` of config.yaml; an app that ends with an exit code
other than 0 is shown with the state "error". This entry point ends a stop request with code 0:

- uvicorn shuts down gracefully on SIGTERM, but then raises the signal again so the process would
  end as "killed by SIGTERM" (exit code 143). Here the signal is forgotten after the shutdown.
- Open connections get ``GRACEFUL_SHUTDOWN`` seconds to finish.
- Background work runs in threads (asyncio.to_thread: the daily pull, statistics, weather), which
  Python would wait for at exit, up to 300 s. They get ``WORKER_GRACE`` seconds; a job still running
  then is dropped (its database transaction is rolled back) and the process ends with code 0.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import sys
import threading
import time
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor

import uvicorn

log = logging.getLogger("meterbook")

GRACEFUL_SHUTDOWN = 5.0
WORKER_GRACE = 10.0
WORKER_PREFIX = "meterbook-worker"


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


def run(server: uvicorn.Server) -> None:
    """Run the server like uvicorn does, but on a worker pool whose threads are not waited for."""
    factory = server.config.get_loop_factory()
    loop = factory() if factory else asyncio.new_event_loop()
    executor = ThreadPoolExecutor(thread_name_prefix=WORKER_PREFIX)
    loop.set_default_executor(executor)
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(server.serve())
    finally:
        try:
            tasks = [task for task in asyncio.all_tasks(loop) if not task.done()]
            for task in tasks:
                task.cancel()
            if tasks:
                loop.run_until_complete(asyncio.gather(*tasks, return_exceptions=True))
            loop.run_until_complete(loop.shutdown_asyncgens())
        finally:
            asyncio.set_event_loop(None)
            loop.close()
            # unlike asyncio.run: do not block until running jobs end (see wait_for_workers)
            executor.shutdown(wait=False, cancel_futures=True)


def busy_workers() -> list[threading.Thread]:
    return [t for t in threading.enumerate() if t.name.startswith(WORKER_PREFIX) and t.is_alive()]


def wait_for_workers(grace: float) -> bool:
    """Give running background jobs up to ``grace`` seconds; True when all of them ended."""
    deadline = time.monotonic() + grace
    for thread in busy_workers():
        thread.join(max(0.0, deadline - time.monotonic()))
    return not busy_workers()


def setup_logging() -> None:
    """Meterbook's own messages (start, backups, daily pull, stop) in the app's log, formatted like
    uvicorn's lines; without this only warnings would appear, without a level."""
    from uvicorn.logging import DefaultFormatter

    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(DefaultFormatter("%(levelprefix)s %(message)s", use_colors=False))
    logger = logging.getLogger("meterbook")
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    logger.propagate = False


def main() -> None:
    from . import __version__
    from .instance import display_name

    setup_logging()
    log.info("%s %s starting.", display_name(), __version__)
    config = uvicorn.Config(
        "meterbook.main:create_app",
        factory=True,
        host=os.environ.get("METERBOOK_HOST", "0.0.0.0"),
        port=int(os.environ.get("METERBOOK_PORT", "8099")),
        timeout_graceful_shutdown=GRACEFUL_SHUTDOWN,
    )
    server = Server(config)
    run(server)
    if not server.started:
        sys.exit(3)  # uvicorn's code for a failed startup
    if not wait_for_workers(WORKER_GRACE):
        log.warning("Meterbook stopped while a background job was still running; it runs again after the next start.")
        logging.shutdown()
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(0)  # skip the interpreter's wait for the job's thread
    log.info("Meterbook stopped.")


if __name__ == "__main__":
    main()
