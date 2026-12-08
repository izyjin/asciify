"""# app

The website: upload a photo, get the ASCII art PNG back as a download.

- `GET  /`        - the page (HTML, CSS and JS all inline in `PAGE`)
- `POST /convert` - form field `photo` -> PNG attachment

Photos are converted in memory and never written to disk.

## Abuse limits

- uploads over 25 MB are refused
- images over `MAX_PIXELS` are refused before decoding; big JPEGs are decoded
  at reduced size and everything is shrunk to `MAX_SIDE` first
- each IP gets `RATE_LIMIT` conversions per `RATE_WINDOW` seconds

```bash
python app.py        # local, http://localhost:8000
```

On Railway it runs via `Procfile` (gunicorn).
"""

from __future__ import annotations

import html
import io
import os
import threading
import time
from collections import defaultdict, deque
from pathlib import Path

from flask import Flask, Response, request, send_file
from PIL import Image, UnidentifiedImageError
from werkzeug.middleware.proxy_fix import ProxyFix

from ascii_art import Settings, convert_to_files

# What every upload is converted with.
SETTINGS = Settings(width=160, color=True, dark_bg=True)

MAX_PIXELS = 60_000_000  # refuse anything bigger (a 200 MP phone photo is fine as JPEG, see draft())
MAX_SIDE = 3000  # the art is ~1500 px of detail anyway, so shrink before converting
RATE_LIMIT = 10  # conversions...
RATE_WINDOW = 60  # ...per this many seconds, per IP

app = Flask(__name__)
# Railway's proxy puts the real client IP in X-Forwarded-For; trust exactly one hop.
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1)

_hits: dict[str, deque[float]] = defaultdict(deque)
_hits_lock = threading.Lock()


def rate_limited(ip: str) -> bool:
    """Record a hit for `ip`; True if it is over the limit. In memory, per worker."""
    now = time.monotonic()
    with _hits_lock:
        q = _hits[ip]
        while q and now - q[0] > RATE_WINDOW:
            q.popleft()
        if len(q) >= RATE_LIMIT:
            return True
        q.append(now)
        if len(_hits) > 10_000:  # forget idle IPs so the table can't grow forever
            for k in [k for k, v in _hits.items() if not v or now - v[-1] > RATE_WINDOW]:
                del _hits[k]
        return False
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024  # 25 MB

BANNER = r"""
                   _  _   __
  __ _  ___   ___ (_)(_) / _| _   _
 / _` |/ __| / __|| || || |_ | | | |
| (_| |\__ \| (__ | || ||  _|| |_| |
 \__,_||___/ \___||_||_||_|   \__, |
                              |___/
"""

PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>asciify</title>
<style>
  html,body{height:100%;margin:0}
  body{background:#0e0e10;color:#ececec;font:clamp(10px,2.6vw,15px)/1.25 ui-monospace,Consolas,Menlo,monospace;
       display:flex;flex-direction:column;align-items:center;justify-content:center;gap:1.6em}
  pre{margin:0;font:inherit;white-space:pre}
  #logo{color:#ececec}
  #field{color:#3a3a40;transition:color .4s}
  body.busy #field{color:#9a9aa3}
  #box{cursor:pointer;color:#8a8a92;transition:color .2s}
  #box:hover,body.drag #box,body.busy #box{color:#ececec}
  input{display:none}
  footer{color:#4a4a52}
  footer a{color:inherit}
  footer a:hover{color:#ececec}
</style>
</head>
<body>
<pre id="logo">{{BANNER}}</pre>
<pre id="field"></pre>
<pre id="box" role="button" tabindex="0"></pre>
<input type="file" id="f" accept="image/*">
<footer>photo &rarr; ascii &middot; <a href="https://github.com/izyjin/asciify">source</a></footer>
<script>
const W=40, RAMP=" .':;=cixoVXO0BM";
const f=document.getElementById('f'), box=document.getElementById('box'), field=document.getElementById('field');
let busy=false;

function pad(s){s=s.slice(0,W);const l=Math.floor((W-s.length)/2);return ' '.repeat(l)+s+' '.repeat(W-s.length-l)}
function draw(a,b){
  const edge='+'+'-'.repeat(W)+'+', empty='|'+' '.repeat(W)+'|';
  box.textContent=[edge,empty,'|'+pad(a)+'|','|'+pad(b)+'|',empty,edge].join('\n');
}
draw('[ drop a photo ]','or click to choose one');

// live ascii field: plasma drawn with the converter's own density ramp
const still=matchMedia('(prefers-reduced-motion: reduce)').matches;
let t=0;
function plasma(){
  const rows=[];
  for(let y=0;y<4;y++){
    let r='';
    for(let x=0;x<W+2;x++){
      const v=Math.sin(x*.21+t)+Math.sin(y*.9-t*.7)+Math.sin((x+y*3)*.13+t*.4);
      r+=RAMP[Math.max(0,Math.min(RAMP.length-1,Math.floor((v+3)/6*RAMP.length)))];
    }
    rows.push(r);
  }
  field.textContent=rows.join('\n');
  t+=busy?.25:.05;
  if(!still||busy)requestAnimationFrame(plasma);
}
plasma();

async function go(file){
  if(!file||busy)return;
  busy=true; document.body.classList.add('busy'); if(still)plasma();
  draw('converting...',file.name);
  try{
    const fd=new FormData(); fd.append('photo',file);
    const r=await fetch('/convert',{method:'POST',body:fd});
    if(!r.ok)throw new Error(await r.text());
    const url=URL.createObjectURL(await r.blob());
    const a=document.createElement('a');
    a.href=url; a.download=file.name.replace(/\.[^.]+$/,'')+'_ascii.png';
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(()=>URL.revokeObjectURL(url),10000);
    draw('done :)','drop another one');
  }catch(e){
    draw('x_x  something broke',e.message||'error');
  }finally{
    busy=false; document.body.classList.remove('busy'); f.value='';
  }
}
box.onclick=()=>f.click();
box.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();f.click()}};
f.onchange=()=>go(f.files[0]);
addEventListener('dragover',e=>{e.preventDefault();document.body.classList.add('drag')});
addEventListener('dragleave',()=>document.body.classList.remove('drag'));
addEventListener('drop',e=>{e.preventDefault();document.body.classList.remove('drag');go(e.dataTransfer.files[0])});
</script>
</body>
</html>""".replace("{{BANNER}}", html.escape(BANNER.strip("\n")))


@app.get("/")
def index() -> Response:
    """The upload page."""
    return Response(PAGE, mimetype="text/html")


@app.post("/convert")
def convert():
    """Take the uploaded `photo`, return `<name>_ascii.png`. 400 if it's not an image."""
    if rate_limited(request.remote_addr or "?"):
        return "slow down a bit, try again in a minute", 429
    file = request.files.get("photo")
    if file is None:
        return "no file", 400
    try:
        image = Image.open(file.stream)  # reads only the header, no pixels yet
        image.draft("RGB", (MAX_SIDE, MAX_SIDE))  # JPEG: decode at 1/2, 1/4, 1/8 size
        if image.width * image.height > MAX_PIXELS:
            return "image is too big", 413
        image.load()
        image.thumbnail((MAX_SIDE, MAX_SIDE))
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        return "that's not an image", 400

    png, _ = convert_to_files(image, SETTINGS)
    name = f"{Path(file.filename or 'photo').stem}_ascii.png"
    return send_file(io.BytesIO(png), mimetype="image/png", as_attachment=True, download_name=name)


@app.errorhandler(413)
def too_big(_):
    """Upload over `MAX_CONTENT_LENGTH`."""
    return "file is over 25 MB", 413


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))
