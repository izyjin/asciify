"""Веб-версия: загружаешь фото — сразу скачивается ASCII-арт в PNG.

Локально:  python app.py   (откроется на http://localhost:8000)
Railway:   запускается через Procfile (gunicorn).
"""

from __future__ import annotations

import io
import os
from pathlib import Path

from flask import Flask, Response, request, send_file
from PIL import Image, UnidentifiedImageError

from ascii_art import Settings, convert_to_files

SETTINGS = Settings(width=160, color=True, dark_bg=True)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024  # 25 МБ

PAGE = """<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>asciify</title>
<style>
  html,body{height:100%;margin:0}
  body{background:#0e0e10;color:#ececec;font:16px/1.4 ui-monospace,Consolas,Menlo,monospace;
       display:grid;place-items:center}
  label{display:block;padding:2.5rem 3.5rem;border:1px dashed #555;cursor:pointer;text-align:center}
  label:hover,body.drag label{border-color:#ececec}
  input{display:none}
  small{display:block;margin-top:.5rem;color:#777}
</style>
</head>
<body>
<label><span id="t">загрузить фото</span><small id="s">или перетащи сюда</small>
<input type="file" id="f" accept="image/*"></label>
<script>
const f=document.getElementById('f'),t=document.getElementById('t'),s=document.getElementById('s');
let busy=false;
async function go(file){
  if(!file||busy)return; busy=true;
  t.textContent='обрабатываю…'; s.textContent=file.name;
  try{
    const fd=new FormData(); fd.append('photo',file);
    const r=await fetch('/convert',{method:'POST',body:fd});
    if(!r.ok)throw new Error(await r.text());
    const url=URL.createObjectURL(await r.blob());
    const a=document.createElement('a');
    a.href=url; a.download=file.name.replace(/\\.[^.]+$/,'')+'_ascii.png';
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(()=>URL.revokeObjectURL(url),10000);
    t.textContent='готово, ещё?'; s.textContent='загрузить фото';
  }catch(e){
    t.textContent='не вышло'; s.textContent=e.message||'ошибка';
  }finally{busy=false; f.value='';}
}
f.onchange=()=>go(f.files[0]);
addEventListener('dragover',e=>{e.preventDefault();document.body.classList.add('drag')});
addEventListener('dragleave',()=>document.body.classList.remove('drag'));
addEventListener('drop',e=>{e.preventDefault();document.body.classList.remove('drag');go(e.dataTransfer.files[0])});
</script>
</body>
</html>"""


@app.get("/")
def index() -> Response:
    return Response(PAGE, mimetype="text/html")


@app.post("/convert")
def convert():
    file = request.files.get("photo")
    if file is None:
        return "нет файла", 400
    try:
        image = Image.open(file.stream)
        image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        return "это не картинка", 400

    png, _ = convert_to_files(image, SETTINGS)
    name = f"{Path(file.filename or 'photo').stem}_ascii.png"
    return send_file(io.BytesIO(png), mimetype="image/png", as_attachment=True, download_name=name)


@app.errorhandler(413)
def too_big(_):
    return "файл больше 25 МБ", 413


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))
