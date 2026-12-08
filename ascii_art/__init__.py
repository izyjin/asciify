"""# ascii_art

The conversion engine: photo in, ASCII art out.

## Quick use

```python
from PIL import Image
from ascii_art import Settings, convert_image, render_png

settings = Settings(width=160, color=True)
art = convert_image(Image.open("photo.jpg"), settings)
print(art.text)                              # plain text
render_png(art, settings).save("out.png")    # picture
```

## Modules

| module          | what it does                                             |
|-----------------|----------------------------------------------------------|
| `glyphs.py`     | renders every character of the font and measures it     |
| `preprocess.py` | makes the photo punchier before conversion               |
| `converter.py`  | picks a character for every cell (shape + edges)         |
| `render.py`     | draws the result as a PNG                                |
"""

from .converter import AsciiArt, Settings, Tuning, convert_image
from .render import convert_to_files, render_png

__all__ = ["AsciiArt", "Settings", "Tuning", "convert_image", "convert_to_files", "render_png"]
