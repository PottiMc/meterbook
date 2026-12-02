"""Assemble a self-contained Home Assistant add-on folder in build/addon/meterbook.

Home Assistant builds local add-ons with the add-on folder as Docker context, so
the folder must contain the sources. Copy the result to the `addons` share of
your Home Assistant (Samba or SSH add-on): /addons/meterbook, then
Settings → Add-ons → Add-on Store → ⋮ → Check for updates → "Meterbook" (local).

Usage: python scripts/build_addon.py
"""

from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "build" / "addon" / "meterbook"
IGNORE = shutil.ignore_patterns(
    "node_modules", ".venv", "__pycache__", ".pytest_cache", "dist", "*.pyc", "tests", "scripts", "data"
)


def main() -> None:
    if TARGET.exists():
        shutil.rmtree(TARGET)
    TARGET.mkdir(parents=True)
    for item in (ROOT / "homeassistant" / "meterbook").iterdir():
        dest = TARGET / item.name
        shutil.copytree(item, dest) if item.is_dir() else shutil.copy2(item, dest)
    shutil.copy2(ROOT / "Dockerfile", TARGET / "Dockerfile")
    shutil.copy2(ROOT / ".dockerignore", TARGET / ".dockerignore")
    shutil.copytree(ROOT / "backend", TARGET / "backend", ignore=IGNORE)
    shutil.copytree(ROOT / "frontend", TARGET / "frontend", ignore=IGNORE)
    print(f"Add-on folder ready: {TARGET}")


if __name__ == "__main__":
    main()
