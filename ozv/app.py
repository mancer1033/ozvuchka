"""Озвучка текста с сохранением в MP3. Сервер для Render."""
import asyncio, json, os, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import edge_tts

LIMIT = 3000
SLOTS = threading.Semaphore(2)

VOICES = {
    "ru-RU-DmitryNeural": "Дмитрий (мужской)",
    "ru-RU-SvetlanaNeural": "Светлана (женский)",
    "en-US-AndrewMultilingualNeural": "Эндрю (мужской, возможен акцент)",
    "en-US-BrianMultilingualNeural": "Брайан (мужской, возможен акцент)",
    "fr-FR-RemyMultilingualNeural": "Реми (мужской, возможен акцент)",
    "en-US-AvaMultilingualNeural": "Ава (женский, возможен акцент)",
    "en-US-EmmaMultilingualNeural": "Эмма (женский, возможен акцент)",
}

PAGE = """<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Озвучка MP3</title>
<style>
:root{color-scheme:light dark}
body{max-width:620px;margin:auto;padding:24px 16px;font:17px/1.5 system-ui}
textarea,select,input,button{width:100%;box-sizing:border-box;font:inherit;margin:6px 0 14px}
textarea{height:200px;padding:12px}
button,a{font-weight:700}
button{padding:14px;border:0;border-radius:12px;background:#5b3df5;color:#fff;cursor:pointer}
audio{width:100%}
</style></head><body>
<h1>Напиши, а я озвучу</h1>
<textarea id="text" maxlength="3000" placeholder="Текст для озвучки"></textarea>
<label>Голос<select id="voice">OPTIONS</select></label>
<label>Скорость, %<input id="rate" type="range" min="-50" max="100" value="0"></label>
<label>Высота голоса, Гц<input id="pitch" type="range" min="-50" max="50" value="0"></label>
<button id="go">Озвучить</button>
<p id="status" role="status"></p>
<audio id="player" controls hidden></audio>
<p><a id="save" download="ozvuchka.mp3" hidden>Скачать MP3</a></p>
<script>
const $=id=>document.getElementById(id);
$('go').onclick=async()=>{
  if(!$('text').value.trim()){$('status').textContent='Сначала напиши текст.';return}
  $('go').disabled=true;$('status').textContent='Озвучиваю...';
  $('player').hidden=$('save').hidden=true;
  try{
    const r=await fetch('/tts',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({text:$('text').value,voice:$('voice').value,rate:+$('rate').value,pitch:+$('pitch').value})});
    if(!r.ok)throw new Error(await r.text());
    const url=URL.createObjectURL(await r.blob());
    $('player').src=$('save').href=url;
    $('player').hidden=$('save').hidden=false;
    $('status').textContent='Готово.';
    $('player').play().catch(()=>{});
  }catch(e){$('status').textContent='Не получилось: '+e.message+'. Попробуй ещё раз чуть позже.'}
  $('go').disabled=false;
};
</script></body></html>"""

async def speak(text, voice, rate, pitch):
    audio = bytearray()
    talk = edge_tts.Communicate(text, voice, rate=f"{rate:+d}%", pitch=f"{pitch:+d}Hz")
    async for chunk in talk.stream():
        if chunk["type"] == "audio":
            audio += chunk["data"]
    return bytes(audio)

class Handler(BaseHTTPRequestHandler):
    timeout = 30

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def send(self, code, kind, body):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        options = "".join(f'<option value="{k}">{v}</option>' for k, v in VOICES.items())
        self.send(200, "text/html; charset=utf-8", PAGE.replace("OPTIONS", options).encode())

    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        if self.path != "/tts" or self.headers.get("Content-Type") != "application/json" or not 0 < size <= 40000:
            return self.fail(400, "неверный запрос")
        try:
            d = json.loads(self.rfile.read(size))
            text, voice = str(d["text"])[:LIMIT], d["voice"]
            rate = max(-50, min(100, int(d["rate"])))
            pitch = max(-50, min(50, int(d["pitch"])))
            if voice not in VOICES or not text.strip():
                raise ValueError
        except (ValueError, KeyError, TypeError):
            return self.fail(400, "неверный запрос")
        if not SLOTS.acquire(blocking=False):
            return self.fail(503, "сервер занят")
        try:
            mp3 = asyncio.run(asyncio.wait_for(speak(text, voice, rate, pitch), 90))
            self.send(200, "audio/mpeg", mp3)
        except Exception as e:
            print("Ошибка:", repr(e), flush=True)
            self.fail(502, "сервис голосов не ответил")
        finally:
            SLOTS.release()

    def fail(self, code, message):
        self.send(code, "text/plain; charset=utf-8", message.encode())

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
