"""Рисуем ASCII-арт в PNG.

Не пишем текст построчно, а «собираем мозаику» из заранее нарисованных
символов: так каждый символ стоит ровно в своей клетке, и цветной режим
совпадает с буквами пиксель в пиксель.
"""

from __future__ import annotations

import io

import numpy as np
from PIL import Image

from .converter import AsciiArt, Settings, convert_image
from .glyphs import best_font_size, load_glyphs

TARGET_WIDTH_PX = 2000  # примерная ширина итоговой PNG

DARK_BG, DARK_FG = (14, 14, 16), (236, 236, 236)
LIGHT_BG, LIGHT_FG = (250, 250, 247), (18, 18, 20)


def render_png(art: AsciiArt, settings: Settings) -> Image.Image:
    rows, cols = art.indices.shape
    glyphs = load_glyphs(best_font_size(cols, TARGET_WIDTH_PX), art.charset)
    ch, cw = glyphs.cell_h, glyphs.cell_w

    # (rows, cols, ch, cw) -> одна большая маска «чернил» 0..1.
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
    return img if art.colors is not None else img.convert("L")  # ч/б PNG весит меньше


def convert_to_files(image: Image.Image, settings: Settings) -> tuple[bytes, bytes]:
    """Всё сразу: фото -> (PNG в байтах, TXT в байтах). Используется ботом."""
    art = convert_image(image, settings)
    png = io.BytesIO()
    render_png(art, settings).save(png, format="PNG", optimize=True)
    return png.getvalue(), art.text.encode("utf-8")
