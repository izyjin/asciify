"""# render

Draws `AsciiArt` as a PNG.

Text is not typed line by line. Instead the picture is assembled like a mosaic
from the pre-rendered character bitmaps, so every character sits exactly in its
cell and color mode matches the letters pixel for pixel.
"""

from __future__ import annotations

import io

import numpy as np
from PIL import Image

from .converter import AsciiArt, Settings, convert_image
from .glyphs import best_font_size, load_glyphs

TARGET_WIDTH_PX = 2000  # roughly how wide the PNG comes out

DARK_BG, DARK_FG = (14, 14, 16), (236, 236, 236)
LIGHT_BG, LIGHT_FG = (250, 250, 247), (18, 18, 20)


def render_png(art: AsciiArt, settings: Settings) -> Image.Image:
    """Render the art to a PIL image, about `TARGET_WIDTH_PX` wide."""
    rows, cols = art.indices.shape
    glyphs = load_glyphs(best_font_size(cols, TARGET_WIDTH_PX), art.charset)
    ch, cw = glyphs.cell_h, glyphs.cell_w

    # (rows, cols, ch, cw) -> one big ink mask, 0..1.
    mask = glyphs.bitmaps[art.indices].transpose(0, 2, 1, 3).reshape(rows * ch, cols * cw)
    mask = mask[..., None]

    bg = np.array(DARK_BG if settings.dark_bg else LIGHT_BG, dtype=np.float32)
    if art.colors is not None:
        fg = np.repeat(np.repeat(art.colors.astype(np.float32), ch, axis=0), cw, axis=1)
    else:
        fg = np.array(DARK_FG if settings.dark_bg else LIGHT_FG, dtype=np.float32)

    pixels = bg * (1.0 - mask) + fg * mask
    pad = cw * 2
    canvas = np.empty((rows * ch + 2 * pad, cols * cw + 2 * pad, 3), dtype=np.float32)
    canvas[:] = bg
    canvas[pad : pad + rows * ch, pad : pad + cols * cw] = pixels
    img = Image.fromarray(np.clip(canvas + 0.5, 0, 255).astype(np.uint8), "RGB")
    return img if art.colors is not None else img.convert("L")  # grayscale PNG is smaller


def convert_to_files(image: Image.Image, settings: Settings) -> tuple[bytes, bytes]:
    """All in one: photo -> `(PNG bytes, TXT bytes)`. Used by the website."""
    art = convert_image(image, settings)
    png = io.BytesIO()
    render_png(art, settings).save(png, format="PNG", optimize=True)
    return png.getvalue(), art.text.encode("utf-8")
