"""Render the Home Assistant app store images from the app's own icon.

* homeassistant/meterbook/icon.png  128 x 128: frontend/public/icon.svg
* homeassistant/meterbook/logo.png  250 x 100: the icon plus the word "Meterbook" in Inter (the
  font of the app, weight and letter spacing of its sidebar logo), drawn as outlines so the
  result does not depend on the fonts of the machine; transparent background.

Needs frontend/node_modules (``pnpm install``) for the Inter font. Run from the repository root:

    uv run --no-project --with resvg-py --with fonttools --with brotli python scripts/render_app_icons.py
"""

from __future__ import annotations

import io
import re
from pathlib import Path

import resvg_py
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

ROOT = Path(__file__).resolve().parents[1]
ICON = ROOT / "frontend" / "public" / "icon.svg"
FONT = ROOT / "frontend" / "node_modules" / "@fontsource-variable" / "inter" / "files" / "inter-latin-wght-normal.woff2"
OUT = ROOT / "homeassistant" / "meterbook"

WORD = "Meterbook"
WEIGHT = 680  # --fw-bold
TRACKING = -0.02  # em, as .logo in shell.css
# the icon's light indigo: readable on Home Assistant's light and dark cards
INK = "#5b52f0"

LOGO_W, LOGO_H = 250, 100
ICON_SIZE = 64
MARGIN = 4
GAP = 10


def _wordmark(text_width: float) -> tuple[str, float, float]:
    """The word as one SVG path, scaled to ``text_width``; returns (path, height of capitals, width)."""
    font = TTFont(io.BytesIO(FONT.read_bytes()))
    font = instantiateVariableFont(font, {"wght": WEIGHT}, inplace=False)
    upem = font["head"].unitsPerEm
    cmap = font.getBestCmap()
    glyphs = font.getGlyphSet()
    hmtx = font["hmtx"]
    names = [cmap[ord(ch)] for ch in WORD]
    advance = sum(hmtx[n][0] for n in names) + TRACKING * upem * (len(names) - 1)
    scale = text_width / advance
    pen = SVGPathPen(glyphs)
    x = 0.0
    for name in names:
        # font units, y up -> pixels, y down; baseline at y = 0
        glyphs[name].draw(TransformPen(pen, (scale, 0, 0, -scale, x * scale, 0)))
        x += hmtx[name][0] + TRACKING * upem
    cap_height = font["OS/2"].sCapHeight * scale
    return pen.getCommands(), cap_height, advance * scale


def _icon_inner() -> str:
    svg = ICON.read_text(encoding="utf-8")
    return re.search(r"<svg[^>]*>(.*)</svg>", svg, re.S)[1]


def logo_svg() -> str:
    text_x = MARGIN + ICON_SIZE + GAP
    path, cap, width = _wordmark(LOGO_W - MARGIN - text_x)
    baseline = (LOGO_H + cap) / 2
    icon_y = (LOGO_H - ICON_SIZE) / 2
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{LOGO_W}" height="{LOGO_H}" viewBox="0 0 {LOGO_W} {LOGO_H}">'
        f'<g transform="translate({MARGIN} {icon_y}) scale({ICON_SIZE / 64})">{_icon_inner()}</g>'
        f'<path transform="translate({text_x} {baseline:.2f})" fill="{INK}" d="{path}"/>'
        "</svg>"
    )


def main() -> None:
    (OUT / "icon.png").write_bytes(bytes(resvg_py.svg_to_bytes(svg_path=str(ICON), width=128, height=128)))
    (OUT / "logo.png").write_bytes(bytes(resvg_py.svg_to_bytes(svg_string=logo_svg(), width=LOGO_W, height=LOGO_H)))
    print("written:", OUT / "icon.png", OUT / "logo.png")


if __name__ == "__main__":
    main()
