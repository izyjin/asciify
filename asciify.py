"""Превращает фото в ASCII-арт: сохраняет PNG-картинку и .txt файл.

Примеры:
    python asciify.py photo.jpg
    python asciify.py photo.jpg --width 220 --color
    python asciify.py photo.jpg --light --print
    python asciify.py my_photos/ -o results/
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from ascii_art import AsciiArt, Settings, convert_image, render_png

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif"}


def collect_images(paths: list[Path]) -> list[Path]:
    """Файлы берём как есть, из папок — все картинки внутри."""
    found: list[Path] = []
    for p in paths:
        if p.is_dir():
            found += sorted(f for f in p.iterdir() if f.suffix.lower() in IMAGE_EXT)
        elif p.is_file():
            found.append(p)
        else:
            print(f"Не найдено: {p}", file=sys.stderr)
    return found


def print_art(art: AsciiArt) -> None:
    """Печатает арт в терминал; в цветном режиме — с 24-битными ANSI-цветами."""
    if art.colors is None:
        sys.stdout.write(art.text)
        return
    if os.name == "nt":
        os.system("")  # включает поддержку ANSI-цветов в консоли Windows
    out = []
    for line, row in zip(art.lines, art.colors):
        out.append("".join(f"\x1b[38;2;{r};{g};{b}m{ch}" for ch, (r, g, b) in zip(line, row)) + "\x1b[0m")
    sys.stdout.write("\n".join(out) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Фото -> качественный ASCII-арт (PNG + TXT).",
        epilog=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("inputs", nargs="+", type=Path, help="фото или папки с фото")
    parser.add_argument("-w", "--width", type=int, default=160, help="ширина в символах (по умолчанию 160)")
    parser.add_argument("-c", "--color", action="store_true", help="цветной режим")
    parser.add_argument("--light", action="store_true", help="светлый фон (по умолчанию тёмный)")
    parser.add_argument("-o", "--output", type=Path, default=Path("output"), help="куда сохранять (по умолчанию output/)")
    parser.add_argument("-p", "--print", action="store_true", dest="print_", help="также вывести арт в терминал")
    args = parser.parse_args()

    if not 10 <= args.width <= 600:
        parser.error("ширина должна быть от 10 до 600 символов")

    images = collect_images(args.inputs)
    if not images:
        print("Нет картинок для обработки.", file=sys.stderr)
        return 1

    settings = Settings(width=args.width, color=args.color, dark_bg=not args.light)
    suffix = f"w{settings.width}_{'color' if settings.color else 'bw'}_{'dark' if settings.dark_bg else 'light'}"
    args.output.mkdir(parents=True, exist_ok=True)

    failed = 0
    for path in images:
        try:
            image = Image.open(path)
            image.load()
        except (UnidentifiedImageError, OSError) as e:
            print(f"Пропускаю {path}: не удалось открыть ({e})", file=sys.stderr)
            failed += 1
            continue

        started = time.perf_counter()
        art = convert_image(image, settings)
        png = render_png(art, settings)
        stem = args.output / f"{path.stem}_{suffix}"
        png.save(stem.with_suffix(".png"), optimize=True)
        stem.with_suffix(".txt").write_text(art.text, encoding="utf-8")

        if args.print_:
            print_art(art)
        print(f"[OK] {path.name} -> {stem}.png / .txt  ({time.perf_counter() - started:.2f} с)")

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
