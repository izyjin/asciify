# asciify

Превращает фото в **качественный ASCII-арт**, а не в «кашу» из случайных букв.
На выходе получается **PNG-картинка** и **.txt** файл. Можно сделать чёрно-белый или цветной вариант, на тёмном или светлом фоне.

```
 .'',,::::,,:__=ixx]|/!_!=______)c>>>||ccc|iiii]xxoooVVVX000
.'`','',,:_/|ixxxi|///oO0BBBBBBB0OV\\\cc|||\/|ixxoxx]ooVVXX0
---`'',_//ooooxx[//o0B0OXXXOOOO0000BBV\|c<i<ii[[|]xxxooVVVO0
..-._//xoooV/]>\|/OM0VVVVVVVVVXOO0000BBo/o\xxxx|)<)>|xoooVO0
''_//oxoVo/c]/c<||MBVVVoooxxxxooVVXO0OBMOO|xxx[[<<]]xooooXO0
//oVxo/x/(//|c</=XM0Vo/\!-_!!__-=]oVXO0MBX\|xxi||xxxxooVXOOX
/o////=////c====<|MB||\ciooooooV\\)]oVOMX|\\\|[xoxxooooVOOOO
//////VVoc\c=====|\MOoVVXXXXXXXXXXVooVBB|!!!\\xxxoooVVVVoooX
/ioVVVVo|>====\\)=\\OBB0OOOOOOOOOOOO0BX/;====\\oooooooooooix
VVXVoVV|)/==/)|xxx\\\\\OBBB000000BBO///_/(>>cc]oxx]xxooooooo
```
<sub>Чашка кофе, ширина 60 символов (`samples/coffee.png`)</sub>

## Установка

Нужен **Python 3.10 или новее** ([python.org](https://www.python.org/downloads/)).
На Windows в установщике поставьте галочку **«Add python.exe to PATH»**.

1. Скачайте проект: зелёная кнопка **Code → Download ZIP** (и распакуйте) или

   ```bash
   git clone https://github.com/izyjin/asciify.git
   cd asciify
   ```

2. Откройте терминал в папке проекта и создайте окружение («коробку» для библиотек проекта):

   **Windows (PowerShell):**
   ```powershell
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```

   **macOS / Linux:**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

   Строку `activate` нужно повторять каждый раз, когда открываете новый терминал.
   Активное окружение видно по приставке `(.venv)` в начале строки.

## Использование

```bash
python asciify.py photo.jpg
```

Результат появится в папке `output/`: `photo_w160_bw_dark.png` и `photo_w160_bw_dark.txt`.

| Опция | Что делает |
|---|---|
| `-w 220`, `--width 220` | ширина в символах (по умолчанию 160; чем больше, тем детальнее) |
| `-c`, `--color` | цветной режим |
| `--light` | светлый фон с тёмными символами (по умолчанию тёмный фон) |
| `-o папка`, `--output папка` | куда сохранять (по умолчанию `output/`) |
| `-p`, `--print` | дополнительно вывести арт прямо в терминал (с `-c` в цвете) |

Примеры:

```bash
python asciify.py photo.jpg --width 220 --color      # детально и в цвете
python asciify.py photo.jpg -w 80 --print            # посмотреть прямо в терминале
python asciify.py my_photos/ -o results/             # все фото из папки
python asciify.py photo.jpg --help                   # справка
```

Советы:
- `.txt` открывайте **моноширинным** шрифтом (Consolas, Courier, Menlo), иначе строки «поедут».
- В Блокноте белый фон, поэтому для `.txt` лучше подходит режим `--light`.
- Лучше всего получаются контрастные фото с понятным силуэтом.

## Сайт

`app.py` — минимальная веб-страница: выбираешь фото, и сразу скачивается цветной ASCII-арт в PNG (ширина 160, тёмный фон).

```bash
python app.py        # http://localhost:8000
```

На [Railway](https://railway.com) деплоится как есть: New Project → Deploy from GitHub repo, а потом Settings → Networking → Generate Domain. Команду запуска Railway берёт из `Procfile`.

## Сравнение качества

Скрипт конвертирует все фото из `samples/` в разных режимах и складывает результат в `output/`. Удобно, если вы меняете настройки и хотите сравнить «до/после»:

```bash
python scripts/test_convert.py                       # ширина 160, все режимы
python scripts/test_convert.py --widths 100 160 220  # три ширины
```

## Как это работает

1. **Предобработка:** автоконтраст → CLAHE (локальный контраст) → лёгкая резкость (unsharp mask) → гамма-коррекция. Обрабатывается только яркость, поэтому цвета не искажаются.
2. **Измерение шрифта.** Каждый символ рисуется шрифтом DejaVu Sans Mono (лежит в `fonts/`), и программа меряет, сколько в нём «чернил». Из этого **автоматически** строится шкала плотности: 16 символов с равным шагом по яркости, сейчас это ` .':;=cixoVXO0BM`. К ней добавляются символы с выраженной формой: `/ \ | - _ ( ) < > ^ …`.
3. **Пропорции из шрифта.** Клетка символа примерно вдвое выше, чем шире. Это соотношение берётся из метрик шрифта, поэтому картинка не вытягивается.
4. **Выбор символа по форме.** Фото режется на клетки, и каждая клетка сравнивается со всеми символами по плотности и по рисунку внутри (корреляция пикселей). Побеждает самый похожий символ. В ровных местах форма почти не учитывается, поэтому заливка получается чистой, без «каши».
5. **Контуры.** Детектор краёв Sobel находит линии, и на них ставятся направленные символы `/ \ | - _`.
6. **Рисование PNG.** Картинка собирается из тех же нарисованных символов, так что каждый символ точно попадает в свою клетку (в цветном режиме тоже).

### Тонкая настройка

Параметры собраны в двух местах:

- `ascii_art/converter.py`, класс `Tuning`: `shape_weight` (важность формы), `edge_quantile` / `edge_min_strength` (меньше значение — больше контурных символов), `edge_coherence` (насколько прямой должна быть линия).
- `ascii_art/preprocess.py`, класс `PreprocessParams`: `clahe_clip`, `unsharp_amount`, `gamma`.

После изменений запустите `scripts/test_convert.py` и сравните результаты.

## Структура проекта

```
asciify.py            команда для терминала
app.py                сайт (Flask)
ascii_art/            движок конвертации
  glyphs.py           рисование и измерение символов, шкала плотности
  preprocess.py       предобработка фото
  converter.py        выбор символов (форма + контуры)
  render.py           рисование PNG
scripts/test_convert.py   пакетная проверка на samples/
fonts/                DejaVu Sans Mono + лицензия
samples/              тестовые фото
```

## Лицензии

- Код: [MIT](LICENSE) — можно свободно использовать, менять и распространять.
- Шрифт DejaVu Sans Mono: свободная лицензия, см. `fonts/LICENSE-DejaVu.txt`.
- Тестовые фото в `samples/` взяты из набора данных [scikit-image](https://github.com/scikit-image/scikit-image) (public domain / CC0).
