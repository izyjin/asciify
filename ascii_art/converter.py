"""# converter

Turns a picture into a grid of characters.

## Steps

1. **Cell size.** Get the character cell size from the font (e.g. 9x18 px).
   Its aspect ratio keeps the picture from stretching.
2. **Resize.** Scale the photo so it splits evenly into cells:
   `width = cols * cell_w`, `height = rows * cell_h`.
3. **Match.** Compare every cell against *every* character:
   - by **density** - how dark or light the cell is
   - by **shape** - does the pattern inside look like the character
     (normalized pixel correlation)

   The character with the lowest cost wins.
4. **Edges.** On clear edges (Sobel) put directional characters `/ \\ | - _`,
   so lines in the photo stay lines.

Entry point: `convert_image()`.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np
from PIL import Image, ImageOps

from .glyphs import CHARSET, GlyphSet, load_glyphs
from .preprocess import PreprocessParams, enhance, resize

# Font size used to *measure* characters for matching. 15 px gives a 9x18 cell:
# enough detail, and the character width is almost exactly 9 px.
MATCH_FONT_SIZE = 15


@dataclass(frozen=True)
class Settings:
    """What the user chooses."""

    width: int = 160  # width in characters
    color: bool = False  # color mode
    dark_bg: bool = True  # dark background with light characters, or the opposite


@dataclass(frozen=True)
class Tuning:
    """Quality knobs, for experiments with `scripts/test_convert.py`."""

    pre: PreprocessParams = field(default_factory=PreprocessParams)
    charset: str = CHARSET
    shape_weight: float = 0.8  # how much shape matters compared to density
    shape_blur: float = 0.8  # slight blur when comparing shapes (tolerates small shifts)
    edge_quantile: float = 0.70  # only the top 30% of cells by edge strength can become edges
    edge_min_strength: float = 0.20  # and at least 20% of the strongest edge
    edge_coherence: float = 0.50  # how straight an edge must be (0..1)
    edge_margin: float = 0.20  # how much worse than the best match a line character may be


@dataclass
class AsciiArt:
    """The result: a character index per cell, plus cell colors in color mode."""

    indices: np.ndarray  # (rows, cols), index into charset
    charset: str
    colors: np.ndarray | None  # (rows, cols, 3) uint8, or None

    @property
    def lines(self) -> list[str]:
        """The art as a list of strings, one per row."""
        chars = np.array(list(self.charset))
        return ["".join(row) for row in chars[self.indices]]

    @property
    def text(self) -> str:
        """The art as one string, ready to save as .txt."""
        return "\n".join(line.rstrip() for line in self.lines) + "\n"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def to_rgb(image: Image.Image) -> np.ndarray:
    """Rotate by EXIF and flatten transparency onto white."""
    image = ImageOps.exif_transpose(image)
    if image.mode in ("RGBA", "LA", "P"):
        image = image.convert("RGBA")
        background = Image.new("RGBA", image.size, (255, 255, 255, 255))
        image = Image.alpha_composite(background, image)
    return np.asarray(image.convert("RGB"))


def grid_size(img_w: int, img_h: int, cols: int, glyphs: GlyphSet) -> tuple[int, int]:
    """How many rows keep the picture from squashing or stretching."""
    rows = round(cols * (img_h / img_w) / glyphs.aspect)
    return cols, max(1, rows)


def split_cells(a: np.ndarray, rows: int, cols: int, ch: int, cw: int) -> np.ndarray:
    """Cut an image into cells: `(rows*ch, cols*cw[, 3])` -> `(rows, cols, ch, cw[, 3])`."""
    return a.reshape(rows, ch, cols, cw, *a.shape[2:]).swapaxes(1, 2)


def unit_shapes(flat: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Remove the mean and normalize, leaving only the *shape*, not brightness.

    Returns `(unit-length vectors, standard deviation of each vector)`.
    """
    centered = flat - flat.mean(axis=1, keepdims=True)
    norm = np.linalg.norm(centered, axis=1, keepdims=True)
    unit = np.where(norm > 1e-6, centered / np.maximum(norm, 1e-6), 0.0)
    std = norm[:, 0] / np.sqrt(flat.shape[1])
    return unit.astype(np.float32), std.astype(np.float32)


def blur_stack(stack: np.ndarray, sigma: float) -> np.ndarray:
    """Gaussian-blur every image in a stack."""
    if sigma <= 0:
        return stack
    return np.stack([cv2.GaussianBlur(x, (0, 0), sigma) for x in stack])


# ---------------------------------------------------------------------------
# Picking characters
# ---------------------------------------------------------------------------


def match_costs(ink: np.ndarray, glyphs: GlyphSet, rows: int, cols: int, t: Tuning) -> np.ndarray:
    """Cost matrix `(cells, characters)`: lower means a better fit."""
    ch, cw = glyphs.cell_h, glyphs.cell_w

    # Density: normalize the character densities to 0..1 so the darkest cell gets
    # the densest character instead of topping out at its ~30% ink.
    d = glyphs.density
    dens_norm = (d - d.min()) / (d.max() - d.min())
    cells = split_cells(ink, rows, cols, ch, cw).reshape(rows * cols, ch * cw)
    cell_mean = cells.mean(axis=1)
    density_cost = np.abs(cell_mean[:, None] - dens_norm[None, :])

    # Shape: correlation between the blurred cell and the blurred character (-1..1).
    blurred_ink = cv2.GaussianBlur(ink, (0, 0), t.shape_blur) if t.shape_blur > 0 else ink
    cell_shapes, cell_std = unit_shapes(
        split_cells(blurred_ink, rows, cols, ch, cw).reshape(rows * cols, ch * cw)
    )
    glyph_shapes, _ = unit_shapes(blur_stack(glyphs.bitmaps, t.shape_blur).reshape(len(d), -1))
    correlation = cell_shapes @ glyph_shapes.T
    # Shape only matters where the cell has a pattern (cell_std > 0).
    # In flat areas density decides, so there is no letter noise.
    shape_cost = t.shape_weight * cell_std[:, None] * (1.0 - correlation)

    return density_cost + shape_cost


def edge_field(lum: np.ndarray, rows: int, cols: int, ch: int, cw: int):
    """Sobel + structure tensor per cell.

    Returns `(strength, coherence, angle, center_y)`: how strong the edge is,
    how straight, its on-screen angle in degrees, and how far down the cell it runs.
    """
    smooth = cv2.GaussianBlur(lum, (0, 0), max(1.0, cw / 4))
    gx = cv2.Sobel(smooth, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(smooth, cv2.CV_32F, 0, 1, ksize=3)

    def cell_mean(a: np.ndarray) -> np.ndarray:
        return split_cells(a, rows, cols, ch, cw).mean(axis=(2, 3))

    jxx, jyy, jxy = cell_mean(gx * gx), cell_mean(gy * gy), cell_mean(gx * gy)
    strength = np.sqrt(jxx + jyy)
    coherence = np.sqrt((jxx - jyy) ** 2 + 4 * jxy**2) / (jxx + jyy + 1e-9)

    # Gradient direction; the edge line is perpendicular to it.
    grad_angle = 0.5 * np.arctan2(2 * jxy, jxx - jyy)
    line = grad_angle + np.pi / 2
    # On-screen angle (Y up): 0 deg is horizontal, 45 is "/", 90 is "|".
    angle = np.degrees(np.arctan2(-np.sin(line), np.cos(line))) % 180

    # Where the edge runs within the cell height (0 = top, 1 = bottom), for "_" vs "-".
    mag = split_cells(np.sqrt(gx * gx + gy * gy), rows, cols, ch, cw)
    ys = (np.arange(ch, dtype=np.float32) + 0.5) / ch
    center_y = (mag.sum(axis=3) * ys).sum(axis=2) / (mag.sum(axis=(2, 3)) + 1e-9)
    return strength, coherence, angle, center_y


def apply_edges(
    indices: np.ndarray, costs: np.ndarray, lum: np.ndarray, glyphs: GlyphSet, t: Tuning
) -> np.ndarray:
    """Swap in `/ \\ | - _` on strong, straight edges, where they fit well enough."""
    rows, cols = indices.shape
    strength, coherence, angle, center_y = edge_field(lum, rows, cols, glyphs.cell_h, glyphs.cell_w)

    top = np.percentile(strength, 99) + 1e-9
    is_edge = (
        (strength >= np.quantile(strength, t.edge_quantile))
        & (strength / top >= t.edge_min_strength)
        & (coherence >= t.edge_coherence)
    )

    idx = {c: glyphs.chars.index(c) for c in "-_/\\|"}
    # Angle -> character: 0 "-", 45 "/", 90 "|", 135 "\".
    bins = ((angle + 22.5) // 45).astype(int) % 4
    dir_char = np.array([idx["-"], idx["/"], idx["|"], idx["\\"]])[bins]
    # A horizontal edge near the bottom of the cell gets "_" instead of "-".
    dir_char = np.where((bins == 0) & (center_y > 0.68), idx["_"], dir_char)

    flat_costs = costs.reshape(rows, cols, -1)
    best = np.take_along_axis(flat_costs, indices[..., None], axis=2)[..., 0]
    candidate = np.take_along_axis(flat_costs, dir_char[..., None], axis=2)[..., 0]
    # Use the line only if it is not much worse than the best density/shape match.
    use = is_edge & (candidate <= best + t.edge_margin)
    return np.where(use, dir_char, indices)


def cell_colors(rgb: np.ndarray, rows: int, cols: int, ch: int, cw: int, dark_bg: bool) -> np.ndarray:
    """Average color of each cell, a bit more saturated and readable on the background."""
    mean = split_cells(rgb.astype(np.float32) / 255.0, rows, cols, ch, cw).mean(axis=(2, 3))
    hsv = cv2.cvtColor(mean.astype(np.float32), cv2.COLOR_RGB2HSV)
    hsv[..., 1] = np.clip(hsv[..., 1] * 1.25, 0, 1)
    # Very dark characters vanish on a dark background, so lift them;
    # on a light background darken a little instead.
    hsv[..., 2] = 0.35 + 0.65 * hsv[..., 2] if dark_bg else 0.85 * hsv[..., 2]
    out = cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)
    return np.clip(out * 255 + 0.5, 0, 255).astype(np.uint8)


def convert_image(image: Image.Image, settings: Settings, tuning: Tuning | None = None) -> AsciiArt:
    """**Main entry point.** Convert a PIL image into `AsciiArt`.

    Render it with `render_png()` or take `.text` for plain text.
    """
    t = tuning or Tuning()
    glyphs = load_glyphs(MATCH_FONT_SIZE, t.charset)
    rgb = to_rgb(image)
    cols, rows = grid_size(rgb.shape[1], rgb.shape[0], settings.width, glyphs)
    ch, cw = glyphs.cell_h, glyphs.cell_w

    rgb = resize(rgb, cols * cw, rows * ch)
    lum, rgb = enhance(rgb, t.pre)
    # Character "ink": on a dark background characters glow, so ink = light areas.
    ink = lum if settings.dark_bg else 1.0 - lum

    costs = match_costs(ink, glyphs, rows, cols, t)
    indices = costs.argmin(axis=1).reshape(rows, cols)
    indices = apply_edges(indices, costs, lum, glyphs, t)

    colors = cell_colors(rgb, rows, cols, ch, cw, settings.dark_bg) if settings.color else None
    return AsciiArt(indices=indices, charset=glyphs.chars, colors=colors)
