```
                   _  _   __
  __ _  ___   ___ (_)(_) / _| _   _
 / _` |/ __| / __|| || || |_ | | | |
| (_| |\__ \| (__ | || ||  _|| |_| |
 \__,_||___/ \___||_||_||_|   \__, |
                              |___/
```

photo → ascii. not a random letter soup, every character is picked by its shape.

**→ [asciify-production-a4d3ff12.up.railway.app](https://asciify-production-a4d3ff12.up.railway.app/)** drop a photo, get a png.

<img src="docs/site.png" width="480" alt="the site">

## examples

![astronaut, color](docs/astronaut.png)
![cat, color](docs/cat.png)
![camera, black and white](docs/camera.png)
![coffee, light background](docs/coffee.png)

up close:

![zoomed in](docs/zoom.png)

## run it yourself

python 3.10+

```bash
git clone https://github.com/izyjin/asciify.git && cd asciify
python -m venv .venv
.venv\Scripts\activate          # macOS / linux: source .venv/bin/activate
pip install -r requirements.txt
```

```bash
python asciify.py photo.jpg                 # -> output/photo_w160_bw_dark.png + .txt
python asciify.py photo.jpg -w 220 -c       # wider, in color
python asciify.py photo.jpg -w 80 -p        # print to the terminal
python asciify.py photos/ -o results/       # a whole folder
python app.py                               # the website, on localhost:8000
```

| flag | |
|---|---|
| `-w`, `--width` | width in characters, default 160 |
| `-c`, `--color` | color |
| `--light` | light background |
| `-o`, `--output` | output folder, default `output/` |
| `-p`, `--print` | also print to the terminal |

## how it works

1. **preprocess:** autocontrast, CLAHE, unsharp mask, gamma. only brightness is touched, so colors stay true
2. **measure the font:** every glyph of DejaVu Sans Mono is rendered and its ink measured, which builds the density ramp ` .':;=cixoVXO0BM`
3. **match by shape:** the photo is cut into cells, each cell picks the glyph that looks most like it, not just the one that's equally dark
4. **edges:** sobel finds lines and puts `/ \ | - _` on them
5. **render:** the png is assembled from the same glyph bitmaps, so every character lands exactly in its cell

knobs live in `ascii_art/converter.py` (`Tuning`) and `ascii_art/preprocess.py` (`PreprocessParams`). `python scripts/test_convert.py` reruns all `samples/` to compare.

## license

[MIT](LICENSE). font: DejaVu Sans Mono ([license](fonts/LICENSE-DejaVu.txt)). sample photos from [scikit-image](https://github.com/scikit-image/scikit-image) (public domain / CC0).
