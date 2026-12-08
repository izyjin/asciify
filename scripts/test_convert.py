"""Конвертирует все фото из samples/ в output/ — без Telegram.

Запуск (из папки проекта, с активированным окружением):
    python scripts/test_convert.py
    python scripts/test_convert.py --widths 100 160 220
    python scripts/test_convert.py --modes color --bg dark

В output/ появятся файлы вида  cat_w160_bw_dark.png  и  cat_w160_bw_dark.txt
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # чтобы найти пакет ascii_art

from PIL import Image  # noqa: E402

from ascii_art import Settings, convert_image, render_png  # noqa: E402
from ascii_art.converter import MATCH_FONT_SIZE  # noqa: E402
from ascii_art.glyphs import CHARSET, load_glyphs  # noqa: E402

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--input", type=Path, default=ROOT / "samples")
    parser.add_argument("--output", type=Path, default=ROOT / "output")
    parser.add_argument("--widths", type=int, nargs="+", default=[160])
    parser.add_argument("--modes", nargs="+", choices=["bw", "color"], default=["bw", "color"])
    parser.add_argument("--bg", nargs="+", choices=["dark", "light"], default=["dark", "light"])
    args = parser.parse_args()

    photos = sorted(p for p in args.input.iterdir() if p.suffix.lower() in IMAGE_EXT)
    if not photos:
        print(f"В папке {args.input} нет картинок. Положите туда .jpg/.png и запустите снова.")
        return
    args.output.mkdir(parents=True, exist_ok=True)

    glyphs = load_glyphs(MATCH_FONT_SIZE, CHARSET)
    print(f"Клетка символа: {glyphs.cell_w}x{glyphs.cell_h} px, пропорция {glyphs.aspect:.2f}")
    print(f"Набор символов (от светлого к тёмному): {glyphs.ramp!r}\n")

    for photo in photos:
        image = Image.open(photo)
        image.load()
        for width in args.widths:
            for mode in args.modes:
                for bg in args.bg:
                    settings = Settings(width=width, color=(mode == "color"), dark_bg=(bg == "dark"))
                    started = time.perf_counter()
                    art = convert_image(image, settings)
                    png = render_png(art, settings)
                    elapsed = time.perf_counter() - started

                    stem = f"{photo.stem}_w{width}_{mode}_{bg}"
                    png.save(args.output / f"{stem}.png", optimize=True)
                    (args.output / f"{stem}.txt").write_text(art.text, encoding="utf-8")
                    rows, cols = art.indices.shape
                    print(f"{stem:<34} {cols}x{rows} символов, {png.width}x{png.height} px, {elapsed:.2f} с")

    print(f"\nГотово! Результаты в папке: {args.output}")


if __name__ == "__main__":
    main()
