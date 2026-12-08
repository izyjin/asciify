"""Работа со шрифтом: рисуем каждый символ и измеряем его.

Идея простая: чтобы выбрать символ, который «похож» на кусочек картинки,
нужно знать, как этот символ реально выглядит в шрифте. Поэтому мы
рисуем каждый символ в маленькую картинку-клетку (bitmap) и запоминаем:
  * саму картинку символа (для сравнения по форме);
  * сколько «чернил» в ней (плотность) — из этого автоматически
    получается шкала от самого светлого символа к самому тёмному.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

FONT_PATH = Path(__file__).resolve().parent.parent / "fonts" / "DejaVuSansMono.ttf"

# Все печатные ASCII-символы: от пробела (32) до тильды (126).
ALL_ASCII = "".join(chr(code) for code in range(32, 127))

# Кандидаты для «заливки» (ровных областей). Из них автоматически выбираются
# символы, равномерно покрывающие шкалу плотности. Порядок = приоритет:
# при похожей плотности берётся тот, что левее (более «спокойный» на вид).
FILL_POOL = " .`',:;-~^\"=+*!icloxvzsr7tLIJYVTXCO0Q#%&$8BWM@"

# Символы с выраженной формой — для деталей и контуров.
SHAPE_CHARS = "/\\|-_()<>[]'`,.^\":;~!"

RAMP_LEVELS = 16  # сколько ступеней яркости в шкале заливки


def build_charset(font_size: int = 15, levels: int = RAMP_LEVELS) -> str:
    """Строит набор символов: автоматическая шкала плотности + символы формы.

    Плотность меряется по реальному шрифту, поэтому шкала подходит именно ему.
    Если бы мы брали все 95 символов, соседние клетки одинаковой яркости
    получали бы разные буквы (ZZ5S2wk...) — это и есть «каша».
    """
    pool = load_glyphs(font_size, FILL_POOL)
    d = pool.density
    norm = (d - d.min()) / (d.max() - d.min())
    ramp: list[str] = []
    for target in np.linspace(0.0, 1.0, levels):
        # Ближайший по плотности; при почти равенстве (±0.02) — более ранний в пуле.
        err = np.abs(norm - target)
        ok = np.flatnonzero(err <= err.min() + 0.02)
        ch = FILL_POOL[ok[0]]
        if ch not in ramp:
            ramp.append(ch)
    extra = [c for c in SHAPE_CHARS if c not in ramp]
    return "".join(ramp) + "".join(extra)


@dataclass(frozen=True, eq=False)
class GlyphSet:
    """Набор нарисованных символов одного размера шрифта."""

    chars: str
    font_size: int
    advance: float  # настоящая ширина символа в пикселях (из метрик шрифта)
    cell_w: int  # ширина клетки (округлённая)
    cell_h: int  # высота строки = ascent + descent
    bitmaps: np.ndarray  # (K, cell_h, cell_w), 0..1, где 1 = чернила
    density: np.ndarray  # (K,) доля чернил в клетке

    @property
    def aspect(self) -> float:
        """Во сколько раз клетка символа выше, чем шире (обычно ~2)."""
        return self.cell_h / self.advance

    @property
    def ramp(self) -> str:
        """Шкала плотности: символы от самого светлого к самому тёмному."""
        order = np.argsort(self.density, kind="stable")
        return "".join(self.chars[i] for i in order)


@lru_cache(maxsize=32)
def load_glyphs(font_size: int, chars: str = ALL_ASCII, font_path: str = str(FONT_PATH)) -> GlyphSet:
    """Рисует все символы шрифтом заданного размера (результат кешируется)."""
    font = ImageFont.truetype(font_path, font_size)
    ascent, descent = font.getmetrics()
    advance = font.getlength("M")  # в моноширинном шрифте все символы одной ширины
    cell_w = max(1, round(advance))
    cell_h = ascent + descent

    bitmaps = np.zeros((len(chars), cell_h, cell_w), dtype=np.float32)
    for i, ch in enumerate(chars):
        img = Image.new("L", (cell_w, cell_h), 0)
        # Точка (0, 0) с якорем по умолчанию "la" = левый край, линия ascent.
        ImageDraw.Draw(img).text((0, 0), ch, font=font, fill=255)
        bitmaps[i] = np.asarray(img, dtype=np.float32) / 255.0

    density = bitmaps.mean(axis=(1, 2))
    return GlyphSet(chars, font_size, advance, cell_w, cell_h, bitmaps, density)


def best_font_size(cols: int, target_width: int) -> int:
    """Подбирает размер шрифта для PNG, чтобы картинка была ~target_width пикселей.

    Предпочитаем размеры, где ширина символа почти целая: тогда клетки
    ложатся ровно и ничего не «плывёт».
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


# Итоговый набор символов (строится один раз при запуске).
CHARSET = build_charset()
