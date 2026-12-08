"""# preprocess

Makes the photo punchier before it becomes ASCII.

Photos are often flat: low contrast, muddy details. Characters show brightness
only roughly, so the image is boosted first:

1. **autocontrast** - stretch brightness so there are real darks and lights
2. **CLAHE** - local contrast, brings out detail in shadows and highlights
3. **unsharp mask** - a bit of sharpening so edges are crisper
4. **gamma** - fit the midtones to the character densities

Only brightness is touched (the L channel in LAB), so colors stay true,
which matters for color mode.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class PreprocessParams:
    """Knobs for `enhance()`."""

    autocontrast_cutoff: float = 1.0  # % of darkest/lightest pixels to clip
    clahe_clip: float = 1.5  # local contrast strength
    clahe_grid: int = 4  # CLAHE splits the image into grid x grid tiles
    unsharp_amount: float = 0.6  # sharpening strength
    unsharp_sigma: float = 2.0  # sharpening radius in px
    gamma: float = 0.9  # < 1 brighter midtones, > 1 darker


def resize(rgb: np.ndarray, width: int, height: int) -> np.ndarray:
    """Resize: INTER_AREA when shrinking (no moire), cubic when enlarging."""
    h, w = rgb.shape[:2]
    interp = cv2.INTER_AREA if width * height < w * h else cv2.INTER_CUBIC
    return cv2.resize(rgb, (width, height), interpolation=interp)


def enhance(rgb: np.ndarray, p: PreprocessParams) -> tuple[np.ndarray, np.ndarray]:
    """Return `(brightness 0..1 float32, enhanced RGB uint8)`."""
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    lum = lab[:, :, 0].astype(np.float32) / 255.0

    # 1. Autocontrast by percentiles (ignores single stray bright/dark pixels).
    lo, hi = np.percentile(lum, [p.autocontrast_cutoff, 100 - p.autocontrast_cutoff])
    if hi - lo > 1e-3:
        lum = np.clip((lum - lo) / (hi - lo), 0.0, 1.0)

    # 2. CLAHE (needs uint8).
    clahe = cv2.createCLAHE(clipLimit=p.clahe_clip, tileGridSize=(p.clahe_grid, p.clahe_grid))
    lum = clahe.apply((lum * 255).astype(np.uint8)).astype(np.float32) / 255.0

    # 3. Unsharp mask: add back the difference between the image and its blur.
    if p.unsharp_amount > 0:
        blurred = cv2.GaussianBlur(lum, (0, 0), p.unsharp_sigma)
        lum = np.clip(lum + p.unsharp_amount * (lum - blurred), 0.0, 1.0)

    # 4. Gamma.
    lum = np.power(lum, p.gamma, dtype=np.float32)

    lab[:, :, 0] = np.clip(lum * 255, 0, 255).astype(np.uint8)
    return lum, cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)
