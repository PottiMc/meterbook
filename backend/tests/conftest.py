"""Settings for the whole test run."""

import os

# Starlette's TestClient sends "Host: testserver", a host name the server refuses unless it is
# listed (protection against DNS rebinding, see meterbook.security). Set before any app is created.
os.environ["METERBOOK_ALLOWED_HOSTS"] = "testserver"
