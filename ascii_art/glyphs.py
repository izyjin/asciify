"""# glyphs

Everything about the font.

To pick a character that *looks like* a piece of the photo we need to know what
each character really looks like. So every character is drawn into a small
bitmap (one "cell"), and we keep:

- **the bitmap** - used to compare shapes
- **its density** - how much ink it has. Sorting by density gives the
  light-to-dark ramp automatically, tuned to this exact font.

Main entry points: `load_glyphs()` and `CHARSET`.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

FONT_PATH = Path(__file__).resolve().parent.parent / "fonts" / "DejaVuSansMono.ttf"

# Every printable ASCII character, space (32) to tilde (126).
ALL_ASCII = "".join(chr(code) for code in range(32, 127))

# Candidates for flat fill areas. The ramp is picked from these automatically.
# Order = priority: with similar density, the one further left wins (calmer look).
FILL_POOL = " .`',:;-~^\"=+*!icloxvzsr7tLIJYVTXCO0Q#%&$8BWM@"

# Characters with a clear shape, used for details and edges.
SHAPE_CHARS = "/\\|-_()<>[]'`,.^\":;~!"

RAMP_LEVELS = 16  # how many brightness steps the fill ramp has


def build_charset(font_size: int = 15, levels: int = RAMP_LEVELS) -> str:
    """Build the character set: an evenly spaced density ramp + shape characters.

    Why not all 95 characters? Neighbouring cells of the same brightness would get
    different letters (`ZZ5S2wk...`), which is exactly the "letter soup" look.
    """
    pool = load_glyphs(font_size, FILL_POOL)
    d = pool.density
    norm = (d - d.min()) / (d.max() - d.min())
    ramp: list[str] = []
    for target in np.linspace(0.0, 1.0, levels):
        # Closest density; on a near tie (within 0.02) the earlier one in the pool.
        err = np.abs(norm - target)
        ok = np.flatnonzero(err <= err.min() + 0.02)
        ch = FILL_POOL[ok[0]]
        if ch not in ramp:
            ramp.append(ch)
    extra = [c for c in SHAPE_CHARS if c not in ramp]
    return "".join(ramp) + "".join(extra)


@dataclass(frozen=True, eq=False)
class GlyphSet:
    """A set of rendered characters at one font size."""

    chars: str
    font_size: int
    advance: float  # true character width in px, from the font metrics
    cell_w: int  # cell width (rounded)
    cell_h: int  # line height = ascent + descent
    bitmaps: np.ndarray  # (K, cell_h, cell_w), 0..1, 1 = ink
    density: np.ndarray  # (K,) share of ink in the cell

    @property
    def aspect(self) -> float:
        """How many times taller than wide a cell is (about 2)."""
        return self.cell_h / self.advance

    @property
    def ramp(self) -> str:
        """The characters sorted from lightest to darkest."""
        order = np.argsort(self.density, kind="stable")
        return "".join(self.chars[i] for i in order)


@lru_cache(maxsize=32)
def load_glyphs(font_size: int, chars: str = ALL_ASCII, font_path: str = str(FONT_PATH)) -> GlyphSet:
    """Render `chars` at `font_size` and measure them. Cached."""
    font = ImageFont.truetype(font_path, font_size)
    ascent, descent = font.getmetrics()
    advance = font.getlength("M")  # monospace: every character has the same width
    cell_w = max(1, round(advance))
    cell_h = ascent + descent

    bitmaps = np.zeros((len(chars), cell_h, cell_w), dtype=np.float32)
    for i, ch in enumerate(chars):
        img = Image.new("L", (cell_w, cell_h), 0)
        # (0, 0) with the default "la" anchor = left edge, ascender line.
        ImageDraw.Draw(img).text((0, 0), ch, font=font, fill=255)
        bitmaps[i] = np.asarray(img, dtype=np.float32) / 255.0

    density = bitmaps.mean(axis=(1, 2))
    return GlyphSet(chars, font_size, advance, cell_w, cell_h, bitmaps, density)


def best_font_size(cols: int, target_width: int) -> int:
    """Pick a font size so the PNG comes out about `target_width` px wide.

    Sizes where the character width is almost a whole number are preferred,
    so cells line up exactly and nothing drifts.
    """
    best, best_score = 12, float("inf")
    for size in range(8, 61):
        font = ImageFont.truetype(str(FONT_PATH), size)
        adv = font.getlength("M")
        width = round(adv) * cols
        score = abs(width - target_width) / target_width + 3 * abs(adv - round(adv)) / adv
        if score < best_score:
            best, best_score = size, score
    return best


# The final character set, built once at import.
CHARSET = build_charset()
