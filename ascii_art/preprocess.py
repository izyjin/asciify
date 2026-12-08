"""Предобработка фото перед превращением в ASCII.

Обычное фото часто «плоское»: мало контраста, мутные детали. Символы
передают яркость грубо, поэтому картинку сначала делаем выразительнее:
  1. автоконтраст  — растягиваем яркость, чтобы были и тёмные, и светлые места;
  2. CLAHE         — локальный контраст (детали в тенях и на свету);
  3. unsharp mask  — лёгкая резкость, чтобы контуры были чётче;
  4. гамма         — подстраиваем средние тона под плотность символов.

Работаем только с яркостью (канал L в цветовом пространстве LAB),
поэтому цвета не искажаются — это важно для цветного режима.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class PreprocessParams:
    autocontrast_cutoff: float = 1.0  # сколько % самых тёмных/светлых пикселей «отрезать»
    clahe_clip: float = 1.5  # сила локального контраста
    clahe_grid: int = 4  # на сколько областей делить картинку для CLAHE
    unsharp_amount: float = 0.6  # сила резкости
    unsharp_sigma: float = 2.0  # радиус резкости в пикселях
    gamma: float = 0.9  # < 1 — светлее средние тона, > 1 — темнее


def resize(rgb: np.ndarray, width: int, height: int) -> np.ndarray:
    """Меняет размер: INTER_AREA для уменьшения (без ряби), кубическая для увеличения."""
    h, w = rgb.shape[:2]
    interp = cv2.INTER_AREA if width * height < w * h else cv2.INTER_CUBIC
    return cv2.resize(rgb, (width, height), interpolation=interp)


def enhance(rgb: np.ndarray, p: PreprocessParams) -> tuple[np.ndarray, np.ndarray]:
    """Возвращает (яркость 0..1 float32, улучшенное RGB uint8)."""
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    lum = lab[:, :, 0].astype(np.float32) / 255.0

    # 1. Автоконтраст по процентилям (устойчив к одиночным ярким/тёмным пикселям).
    lo, hi = np.percentile(lum, [p.autocontrast_cutoff, 100 - p.autocontrast_cutoff])
    if hi - lo > 1e-3:
        lum = np.clip((lum - lo) / (hi - lo), 0.0, 1.0)

    # 2. CLAHE (работает с uint8).
    clahe = cv2.createCLAHE(clipLimit=p.clahe_clip, tileGridSize=(p.clahe_grid, p.clahe_grid))
    lum = clahe.apply((lum * 255).astype(np.uint8)).astype(np.float32) / 255.0

    # 3. Unsharp mask: добавляем разницу между картинкой и её размытой копией.
    if p.unsharp_amount > 0:
        blurred = cv2.GaussianBlur(lum, (0, 0), p.unsharp_sigma)
        lum = np.clip(lum + p.unsharp_amount * (lum - blurred), 0.0, 1.0)

    # 4. Гамма-коррекция.
    lum = np.power(lum, p.gamma, dtype=np.float32)

    lab[:, :, 0] = np.clip(lum * 255, 0, 255).astype(np.uint8)
    return lum, cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)
