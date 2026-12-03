"""Assemble a self-contained Home Assistant add-on folder in build/addon/meterbook.

Home Assistant builds local add-ons with the add-on folder as Docker context, so
the folder must contain the sources. Copy the result to the `addons` share of
your Home Assistant (Samba or SSH add-on): /addons/meterbook, then
Settings → Add-ons → Add-on Store → ⋮ → Check for updates → "Meterbook" (local).

The published add-on (repository in Home Assistant's add-on store) uses prebuilt images instead;
this folder is for trying out changes before a release.

Usage: python scripts/build_addon.py
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "build" / "addon" / "meterbook"
IGNORE = shutil.ignore_patterns(
    "node_modules", ".venv", "__pycache__", ".pytest_cache", "dist", "*.pyc", "tests", "scripts", "data",
    # never ship a database or other local data into the add-on
    "*.sqlite", "*.sqlite-*", "*.db", "backups", "imports", "lokal",
)


def check_version() -> str:
    """The add-on version (config.yaml) must be the app version (meterbook/__init__.py): Home
    Assistant offers an update only for a new add-on version, and the app backs up the database
    before a new version migrates it."""
    config = (ROOT / "homeassistant" / "meterbook" / "config.yaml").read_text(encoding="utf-8")
    init = (ROOT / "backend" / "src" / "meterbook" / "__init__.py").read_text(encoding="utf-8")
    addon = re.search(r'^version:\s*"?([^"\s]+)"?', config, re.M)
    app = re.search(r'^__version__\s*=\s*"([^"]+)"', init, re.M)
    if not addon or not app or addon[1] != app[1]:
        raise SystemExit(f"Version mismatch: config.yaml {addon and addon[1]} vs. meterbook {app and app[1]}")
    return app[1]


def main() -> None:
    version = check_version()
    if TARGET.exists():
        shutil.rmtree(TARGET)
    TARGET.mkdir(parents=True)
    for item in (ROOT / "homeassistant" / "meterbook").iterdir():
        dest = TARGET / item.name
        shutil.copytree(item, dest) if item.is_dir() else shutil.copy2(item, dest)
    # a local add-on is built from these sources: without "image:" Home Assistant does not pull the
    # published image but builds the Dockerfile in this folder
    config = TARGET / "config.yaml"
    text = config.read_text(encoding="utf-8")
    text = re.sub(r"^# Prebuilt by .*\n(?:# .*\n)*", "", text, flags=re.M)
    text = re.sub(r"^image: .*\n", "", text, flags=re.M)
    config.write_text(text, encoding="utf-8")
    # built on the device for its own platform; a builder without BuildKit knows no $BUILDPLATFORM
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    (TARGET / "Dockerfile").write_text(dockerfile.replace("FROM --platform=$BUILDPLATFORM ", "FROM "), encoding="utf-8")
    shutil.copy2(ROOT / ".dockerignore", TARGET / ".dockerignore")
    shutil.copytree(ROOT / "backend", TARGET / "backend", ignore=IGNORE)
    shutil.copytree(ROOT / "frontend", TARGET / "frontend", ignore=IGNORE)
    print(f"Add-on folder ready (version {version}): {TARGET}")


if __name__ == "__main__":
    main()
