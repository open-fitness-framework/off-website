#!/usr/bin/env python3
"""Regenerate the website's built assets: web fonts, logo SVGs and the social preview image.

Usage (from the repository root):

    python3 -m venv .venv && . .venv/bin/activate
    pip install -r tools/requirements.txt
    python3 tools/build_assets.py            # everything
    python3 tools/build_assets.py fonts      # only the web fonts
    python3 tools/build_assets.py logos      # only the logo SVGs and favicon
    python3 tools/build_assets.py og         # only the social preview image

The source fonts are downloaded once from a pinned commit of the Google Fonts
repository into tools/.cache/. Outputs are written into public/.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import urllib.request
from pathlib import Path

from fontTools import subset
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

ROOT = Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "public"
CACHE = Path(__file__).resolve().parent / ".cache"

# Pinned commit of https://github.com/google/fonts, so builds are reproducible.
GOOGLE_FONTS_COMMIT = "4662aa00aa3cbe69de11428b65ead922c2ab9683"
GOOGLE_FONTS_RAW = f"https://raw.githubusercontent.com/google/fonts/{GOOGLE_FONTS_COMMIT}/ofl"

SOURCES = {
    "bricolage.ttf": "bricolagegrotesque/BricolageGrotesque%5Bopsz%2Cwdth%2Cwght%5D.ttf",
    "bricolage-OFL.txt": "bricolagegrotesque/OFL.txt",
    "schibsted.ttf": "schibstedgrotesk/SchibstedGrotesk%5Bwght%5D.ttf",
    "schibsted-OFL.txt": "schibstedgrotesk/OFL.txt",
}

# Characters the site uses: Basic Latin, Latin-1 Supplement and a few typographic marks
# (dashes, curly quotes, ellipsis, bullet, greater-than-or-equal).
UNICODES = "U+0020-007E,U+00A0-00FF,U+2013,U+2014,U+2018,U+2019,U+201C,U+201D,U+2026,U+2265,U+2022"
LAYOUT_FEATURES = ["kern", "liga", "calt", "ccmp", "locl", "mark", "mkmk"]

# Design system colours (see the OFF design system tokens).
BRAND = "#1d5f94"
BRAND_DARK = "#6fa8d6"
BRAND_TINT = "#dce8f2"
INK = "#13303f"
INK_DARK = "#e8efec"
GROUND = "#f2f5f4"


# --------------------------------------------------------------------------- sources

def source(name: str) -> Path:
    """Return the cached source file, downloading it on first use."""
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / name
    if not path.exists():
        url = f"{GOOGLE_FONTS_RAW}/{SOURCES[name]}"
        print(f"  downloading {url}")
        with urllib.request.urlopen(url) as response:  # noqa: S310 (fixed https URL)
            path.write_bytes(response.read())
    return path


def bricolage_instance(weight: int, opsz: int) -> TTFont:
    font = TTFont(source("bricolage.ttf"))
    return instantiateVariableFont(font, {"wght": weight, "opsz": opsz, "wdth": 100})


# --------------------------------------------------------------------------- fonts

def write_woff2(font: TTFont, target: Path) -> None:
    # Save the instance and read it back before subsetting: the subsetter needs fully
    # loaded tables, not the lazily instanced ones.
    CACHE.mkdir(parents=True, exist_ok=True)
    staged = CACHE / f"{target.stem}.ttf"
    font.save(staged)
    font = TTFont(staged)
    # Keep builds reproducible: use the source font's timestamp instead of "now".
    font.recalcTimestamp = False
    font["head"].modified = font["head"].created
    options = subset.Options()
    options.flavor = "woff2"
    options.layout_features = LAYOUT_FEATURES
    options.name_IDs = ["*"]
    options.notdef_outline = True
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=subset.parse_unicodes(UNICODES))
    subsetter.subset(font)
    font.flavor = "woff2"
    font.save(target)
    print(f"  wrote {target.relative_to(ROOT)} ({target.stat().st_size} bytes)")


def build_fonts() -> None:
    print("Web fonts")
    out = PUBLIC / "assets" / "fonts"
    out.mkdir(parents=True, exist_ok=True)
    # Headlines and stamps: two static instances of Bricolage Grotesque.
    write_woff2(bricolage_instance(700, 48), out / "bricolage-grotesque-700.woff2")
    write_woff2(bricolage_instance(800, 24), out / "bricolage-grotesque-800.woff2")
    # Text: Schibsted Grotesk, kept variable between 400 and 600.
    schibsted = instantiateVariableFont(TTFont(source("schibsted.ttf")), {"wght": (400, 600)})
    write_woff2(schibsted, out / "schibsted-grotesk-400-600.woff2")
    shutil.copyfile(source("bricolage-OFL.txt"), out / "OFL-Bricolage-Grotesque.txt")
    shutil.copyfile(source("schibsted-OFL.txt"), out / "OFL-Schibsted-Grotesk.txt")


# --------------------------------------------------------------------------- text to outlines

class Outliner:
    """Shapes text with HarfBuzz and returns it as SVG path data, so SVGs need no font."""

    def __init__(self, font: TTFont, font_path: Path):
        import uharfbuzz as hb

        self.hb = hb
        self.font = font
        self.glyphs = font.getGlyphSet()
        self.order = font.getGlyphOrder()
        self.upm = font["head"].unitsPerEm
        self.ascent = font["hhea"].ascent
        self.descent = -font["hhea"].descent
        self.hb_font = hb.Font(hb.Face(hb.Blob.from_file_path(str(font_path))))

    def line(self, text: str, x0: float, baseline: float, size: float, tracking_em: float = -0.01):
        buffer = self.hb.Buffer()
        buffer.add_str(text)
        buffer.guess_segment_properties()
        self.hb.shape(self.hb_font, buffer, {"kern": True})
        scale = size / self.upm
        x = x0
        commands = []
        for info, pos in zip(buffer.glyph_infos, buffer.glyph_positions):
            pen = SVGPathPen(self.glyphs)
            transform = (scale, 0, 0, -scale, x + pos.x_offset * scale, baseline - pos.y_offset * scale)
            self.glyphs[self.order[info.codepoint]].draw(TransformPen(pen, transform))
            commands.append(pen.getCommands())
            x += pos.x_advance * scale + tracking_em * size
        return " ".join(c for c in commands if c), x

    def stacked_words(self, words, x0: float, top: float, size: float, line_height: float):
        """Set one word per line, each line box centred on the font's ascent plus descent."""
        paths, right = [], 0.0
        content = (self.ascent + self.descent) * size / self.upm
        for i, word in enumerate(words):
            baseline = top + i * line_height + (line_height - content) / 2 + self.ascent * size / self.upm
            path, x = self.line(word, x0, baseline, size)
            paths.append(path)
            right = max(right, x)
        return " ".join(paths), right


def wordmark_outliner() -> Outliner:
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / "bricolage-700-opsz48.ttf"
    if not path.exists():
        bricolage_instance(700, 48).save(path)
    return Outliner(TTFont(path), path)


# --------------------------------------------------------------------------- logo

# The mark: a profile tag with "OFF" and a checkmark cut out as a stencil, laid over a
# report tag that hangs from the same punch hole (rotated 6 degrees about the hole).
TAG = "M20 0H68L88 20V102Q88 110 80 110H8Q0 110 0 102V20Z"
HOLE = "M52 20A8 8 0 1 0 36 20A8 8 0 1 0 52 20Z"
LETTERS = (
    "M23 55.15A13 13 0 0 0 23 80.85L23 74.18A6.5 6.5 0 0 1 23 61.82Z "
    "M27 55.15A13 13 0 0 1 27 80.85L27 74.18A6.5 6.5 0 0 0 27 61.82Z "
    "M43 55H50V81H43Z M52 55H60V62H52Z M52 66H58V72H52Z "
    "M64 55H71V81H64Z M73 55H81V62H73Z M73 66H79V72H73Z"
)
CHECK = "M35.23 96.77L42 103.54L54.77 90.77L51.23 87.23L42 96.46L38.77 93.23Z"
BIG_CHECK = "M25.76 74.24L40 88.49L64.24 64.24L55.76 55.76L40 71.51L34.24 65.76Z"
TITLE = "Open Fitness Framework"


def mark(front: str, back: str, back_stroke: str | None = None) -> str:
    stroke = f' stroke="{back_stroke}" stroke-width="2"' if back_stroke else ""
    return (
        f'<path transform="translate(25 6) rotate(6 44 20)" fill-rule="evenodd" fill="{back}"{stroke} '
        f'd="{TAG} {HOLE}"/>'
        f'<path transform="translate(25 6)" fill-rule="evenodd" fill="{front}" '
        f'd="{TAG} {HOLE} {LETTERS} {CHECK}"/>'
    )


def favicon_mark() -> str:
    # At 16 to 23 px the letters drop out: one tag, a larger hole and a larger checkmark.
    return (
        f'<path transform="translate(25 6)" fill-rule="evenodd" fill="{BRAND}" '
        f'd="{TAG} M56 20A12 12 0 1 0 32 20A12 12 0 1 0 56 20Z"/>'
        f'<path transform="translate(25 6)" fill="{BRAND_TINT}" d="{BIG_CHECK}"/>'
    )


def svg(width: int, height: int, body: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img"><title>{TITLE}</title>{body}</svg>\n'
    )


def lockup_parts(outliner: Outliner):
    words, right = outliner.stacked_words(["Open", "Fitness", "Framework"], x0=154, top=1, size=44, line_height=42)
    return words, int(right + 12)


def build_logos() -> None:
    print("Logos")
    outliner = wordmark_outliner()
    words, width = lockup_parts(outliner)
    out = PUBLIC / "assets" / "logo"
    out.mkdir(parents=True, exist_ok=True)
    files = {
        out / "off-lockup.svg": svg(width, 128, mark(BRAND, BRAND_TINT, BRAND) + f'<path fill="{INK}" d="{words}"/>'),
        out / "off-lockup-reversed.svg": svg(width, 128, mark(BRAND_DARK, BRAND_TINT) + f'<path fill="{INK_DARK}" d="{words}"/>'),
        out / "off-icon.svg": svg(128, 128, mark(BRAND, BRAND_TINT, BRAND)),
        PUBLIC / "favicon.svg": svg(128, 128, favicon_mark()),
    }
    for path, content in files.items():
        path.write_text(content, encoding="utf-8")
        print(f"  wrote {path.relative_to(ROOT)}")


# --------------------------------------------------------------------------- social preview

def build_og_image() -> None:
    import cairosvg

    print("Social preview image")
    outliner = wordmark_outliner()
    words, _ = lockup_parts(outliner)
    lockup = mark(BRAND, BRAND_TINT, BRAND) + f'<path fill="{INK}" d="{words}"/>'
    headline = [
        outliner.line(text, 80, 330 + i * 70, 60, -0.02)[0]
        for i, text in enumerate(["An open evidence layer for", "data fitness and interoperability"])
    ]
    status, _ = outliner.line("Draft 0.3, open for review", 100, 499, 20, 0)
    image = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630">'
        f'<rect width="1200" height="630" fill="{GROUND}"/>'
        f'<g transform="translate(80 70) scale(1.1)">{lockup}</g>'
        f'<path fill="{INK}" d="{" ".join(headline)}"/>'
        f'<rect x="80" y="470" width="240" height="44" rx="22" fill="{BRAND_TINT}"/>'
        f'<path fill="{INK}" d="{status}"/>'
        f'<rect x="0" y="600" width="1200" height="30" fill="{BRAND}"/>'
        "</svg>"
    )
    target = PUBLIC / "assets" / "og-image.png"
    cairosvg.svg2png(bytestring=image.encode(), write_to=str(target), output_width=1200, output_height=630)
    print(f"  wrote {target.relative_to(ROOT)}")


# --------------------------------------------------------------------------- main

STEPS = {"fonts": build_fonts, "logos": build_logos, "og": build_og_image}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("steps", nargs="*", choices=list(STEPS), help="what to build (default: everything)")
    args = parser.parse_args(argv)
    for name in args.steps or STEPS:
        STEPS[name]()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
