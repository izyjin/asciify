"""Превращение картинки в сетку символов.

Как это работает (по шагам):
  1. Узнаём размер клетки символа из шрифта (например 9×18 пикселей).
     Отсюда же берём соотношение сторон, чтобы картинка не вытягивалась.
  2. Масштабируем фото так, чтобы оно делилось ровно на клетки:
     ширина = cols × ширина_клетки, высота = rows × высота_клетки.
  3. Для каждой клетки сравниваем её со ВСЕМИ символами шрифта:
       * по плотности — насколько клетка тёмная/светлая;
       * по форме — похож ли рисунок внутри клетки на рисунок символа
         (нормированная корреляция пикселей).
     Берём символ с наименьшей «ошибкой».
  4. На чётких контурах (детектор Sobel) ставим направленные символы
     / \\ | - _ — так линии на картинке остаются линиями.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np
from PIL import Image, ImageOps

from .glyphs import CHARSET, GlyphSet, load_glyphs
from .preprocess import PreprocessParams, enhance, resize

# Размер шрифта, которым «меряем» символы при сравнении. 15 px даёт клетку
# 9×18 — достаточно деталей, и ширина символа почти ровно 9 px.
MATCH_FONT_SIZE = 15


@dataclass(frozen=True)
class Settings:
    """Настройки, которые пользователь меняет кнопками."""

    width: int = 160  # ширина в символах
    color: bool = False  # цветной режим
    dark_bg: bool = True  # тёмный фон (светлые символы) или светлый


@dataclass(frozen=True)
class Tuning:
    """Тонкая настройка качества (для экспериментов в scripts/test_convert.py)."""

    pre: PreprocessParams = field(default_factory=PreprocessParams)
    charset: str = CHARSET
    shape_weight: float = 0.8  # насколько важна форма по сравнению с плотностью
    shape_blur: float = 0.8  # лёгкое размытие при сравнении форм (терпимость к сдвигу)
    edge_quantile: float = 0.70  # контуром может стать только верхние 30% клеток по силе
    edge_min_strength: float = 0.20  # и не слабее 20% от самых сильных контуров
    edge_coherence: float = 0.50  # насколько «прямым» должен быть контур (0..1)
    edge_margin: float = 0.20  # насколько символ-линия может быть хуже лучшего


@dataclass
class AsciiArt:
    """Результат: индексы символов и (для цветного режима) цвета клеток."""

    indices: np.ndarray  # (rows, cols) — номер символа в charset
    charset: str
    colors: np.ndarray | None  # (rows, cols, 3) uint8 или None

    @property
    def lines(self) -> list[str]:
        chars = np.array(list(self.charset))
        return ["".join(row) for row in chars[self.indices]]

    @property
    def text(self) -> str:
        return "\n".join(line.rstrip() for line in self.lines) + "\n"


# ---------------------------------------------------------------------------
# Вспомогательные функции
# ---------------------------------------------------------------------------


def to_rgb(image: Image.Image) -> np.ndarray:
    """Поворачивает фото по EXIF и убирает прозрачность (кладёт на белый фон)."""
    image = ImageOps.exif_transpose(image)
    if image.mode in ("RGBA", "LA", "P"):
        image = image.convert("RGBA")
        background = Image.new("RGBA", image.size, (255, 255, 255, 255))
        image = Image.alpha_composite(background, image)
    return np.asarray(image.convert("RGB"))


def grid_size(img_w: int, img_h: int, cols: int, glyphs: GlyphSet) -> tuple[int, int]:
    """Сколько строк нужно, чтобы картинка не сплющилась и не вытянулась."""
    rows = round(cols * (img_h / img_w) / glyphs.aspect)
    return cols, max(1, rows)


def split_cells(a: np.ndarray, rows: int, cols: int, ch: int, cw: int) -> np.ndarray:
    """(rows*ch, cols*cw[, 3]) -> (rows, cols, ch, cw[, 3]): режем картинку на клетки."""
    return a.reshape(rows, ch, cols, cw, *a.shape[2:]).swapaxes(1, 2)


def unit_shapes(flat: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Убирает среднее и нормирует: остаётся только «форма» без яркости.

    Возвращает (векторы длины 1, стандартное отклонение каждого вектора).
    """
    centered = flat - flat.mean(axis=1, keepdims=True)
    norm = np.linalg.norm(centered, axis=1, keepdims=True)
    unit = np.where(norm > 1e-6, centered / np.maximum(norm, 1e-6), 0.0)
    std = norm[:, 0] / np.sqrt(flat.shape[1])
    return unit.astype(np.float32), std.astype(np.float32)


def blur_stack(stack: np.ndarray, sigma: float) -> np.ndarray:
    if sigma <= 0:
        return stack
    return np.stack([cv2.GaussianBlur(x, (0, 0), sigma) for x in stack])


# ---------------------------------------------------------------------------
# Выбор символов
# ---------------------------------------------------------------------------


def match_costs(ink: np.ndarray, glyphs: GlyphSet, rows: int, cols: int, t: Tuning) -> np.ndarray:
    """Матрица ошибок (клеток × символов): чем меньше, тем символ лучше."""
    ch, cw = glyphs.cell_h, glyphs.cell_w

    # Плотность: нормируем шкалу символов к 0..1, чтобы самая тёмная клетка
    # получала самый плотный символ, а не «упиралась» в его 30% чернил.
    d = glyphs.density
    dens_norm = (d - d.min()) / (d.max() - d.min())
    cells = split_cells(ink, rows, cols, ch, cw).reshape(rows * cols, ch * cw)
    cell_mean = cells.mean(axis=1)
    density_cost = np.abs(cell_mean[:, None] - dens_norm[None, :])

    # Форма: корреляция размытых клетки и символа (от -1 до 1).
    blurred_ink = cv2.GaussianBlur(ink, (0, 0), t.shape_blur) if t.shape_blur > 0 else ink
    cell_shapes, cell_std = unit_shapes(
        split_cells(blurred_ink, rows, cols, ch, cw).reshape(rows * cols, ch * cw)
    )
    glyph_shapes, _ = unit_shapes(blur_stack(glyphs.bitmaps, t.shape_blur).reshape(len(d), -1))
    correlation = cell_shapes @ glyph_shapes.T
    # Форма важна только там, где в клетке есть рисунок (cell_std > 0).
    # В ровной заливке решает плотность, поэтому нет «шума» из букв.
    shape_cost = t.shape_weight * cell_std[:, None] * (1.0 - correlation)

    return density_cost + shape_cost


def edge_field(lum: np.ndarray, rows: int, cols: int, ch: int, cw: int):
    """Sobel + структурный тензор по клеткам: сила, «прямота», угол и высота контура."""
    smooth = cv2.GaussianBlur(lum, (0, 0), max(1.0, cw / 4))
    gx = cv2.Sobel(smooth, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(smooth, cv2.CV_32F, 0, 1, ksize=3)

    def cell_mean(a: np.ndarray) -> np.ndarray:
        return split_cells(a, rows, cols, ch, cw).mean(axis=(2, 3))

    jxx, jyy, jxy = cell_mean(gx * gx), cell_mean(gy * gy), cell_mean(gx * gy)
    strength = np.sqrt(jxx + jyy)
    coherence = np.sqrt((jxx - jyy) ** 2 + 4 * jxy**2) / (jxx + jyy + 1e-9)

    # Направление градиента; линия контура перпендикулярна ему.
    grad_angle = 0.5 * np.arctan2(2 * jxy, jxx - jyy)
    line = grad_angle + np.pi / 2
    # Угол на экране (ось Y смотрит вверх): 0° — горизонталь, 45° — «/», 90° — «|».
    angle = np.degrees(np.arctan2(-np.sin(line), np.cos(line))) % 180

    # Где по высоте клетки проходит контур (0 = верх, 1 = низ) — для «_» и «-».
    mag = split_cells(np.sqrt(gx * gx + gy * gy), rows, cols, ch, cw)
    ys = (np.arange(ch, dtype=np.float32) + 0.5) / ch
    center_y = (mag.sum(axis=3) * ys).sum(axis=2) / (mag.sum(axis=(2, 3)) + 1e-9)
    return strength, coherence, angle, center_y


def apply_edges(
    indices: np.ndarray, costs: np.ndarray, lum: np.ndarray, glyphs: GlyphSet, t: Tuning
) -> np.ndarray:
    rows, cols = indices.shape
    strength, coherence, angle, center_y = edge_field(lum, rows, cols, glyphs.cell_h, glyphs.cell_w)

    top = np.percentile(strength, 99) + 1e-9
    is_edge = (
        (strength >= np.quantile(strength, t.edge_quantile))
        & (strength / top >= t.edge_min_strength)
        & (coherence >= t.edge_coherence)
    )

    idx = {c: glyphs.chars.index(c) for c in "-_/\\|"}
    # Угол -> символ: 0° «-», 45° «/», 90° «|», 135° «\».
    bins = ((angle + 22.5) // 45).astype(int) % 4
    dir_char = np.array([idx["-"], idx["/"], idx["|"], idx["\\"]])[bins]
    # Горизонтальный контур у нижнего края клетки — «_» вместо «-».
    dir_char = np.where((bins == 0) & (center_y > 0.68), idx["_"], dir_char)

    flat_costs = costs.reshape(rows, cols, -1)
    best = np.take_along_axis(flat_costs, indices[..., None], axis=2)[..., 0]
    candidate = np.take_along_axis(flat_costs, dir_char[..., None], axis=2)[..., 0]
    # Ставим линию, только если она не сильно хуже лучшего символа по плотности/форме.
    use = is_edge & (candidate <= best + t.edge_margin)
    return np.where(use, dir_char, indices)


def cell_colors(rgb: np.ndarray, rows: int, cols: int, ch: int, cw: int, dark_bg: bool) -> np.ndarray:
    """Средний цвет каждой клетки, чуть насыщеннее и читаемее на выбранном фоне."""
    mean = split_cells(rgb.astype(np.float32) / 255.0, rows, cols, ch, cw).mean(axis=(2, 3))
    hsv = cv2.cvtColor(mean.astype(np.float32), cv2.COLOR_RGB2HSV)
    hsv[..., 1] = np.clip(hsv[..., 1] * 1.25, 0, 1)
    # На тёмном фоне слишком тёмные символы не видны — поднимаем яркость,
    # на светлом — наоборот, немного затемняем.
    hsv[..., 2] = 0.35 + 0.65 * hsv[..., 2] if dark_bg else 0.85 * hsv[..., 2]
    out = cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)
    return np.clip(out * 255 + 0.5, 0, 255).astype(np.uint8)


def convert_image(image: Image.Image, settings: Settings, tuning: Tuning | None = None) -> AsciiArt:
    t = tuning or Tuning()
    glyphs = load_glyphs(MATCH_FONT_SIZE, t.charset)
    rgb = to_rgb(image)
    cols, rows = grid_size(rgb.shape[1], rgb.shape[0], settings.width, glyphs)
    ch, cw = glyphs.cell_h, glyphs.cell_w

    rgb = resize(rgb, cols * cw, rows * ch)
    lum, rgb = enhance(rgb, t.pre)
    # «Чернила» символа: на тёмном фоне символ светится, значит рисуем светлое.
    ink = lum if settings.dark_bg else 1.0 - lum

    costs = match_costs(ink, glyphs, rows, cols, t)
    indices = costs.argmin(axis=1).reshape(rows, cols)
    indices = apply_edges(indices, costs, lum, glyphs, t)

    colors = cell_colors(rgb, rows, cols, ch, cw, settings.dark_bg) if settings.color else None
    return AsciiArt(indices=indices, charset=glyphs.chars, colors=colors)
