import { createServer } from "node:http";
import { readFileSync } from "node:fs";
import { MsEdgeTTS, OUTPUT_FORMAT } from "msedge-tts";

const page = readFileSync(new URL("./dist/index.html", import.meta.url), "utf8");
const voices = new Set([...page.matchAll(/<option value="([^"]+)"/g)].map((m) => m[1]));
let busy = 0;

const clamp = (n, min, max) => Math.max(min, Math.min(max, Math.trunc(Number(n)) || 0));
const signed = (n) => (n < 0 ? `${n}` : `+${n}`);
const escape = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

function send(res, code, body, type = "text/plain; charset=utf-8") {
  res.writeHead(code, { "Content-Type": type });
  res.end(body);
}

async function speak(text, voice, rate, pitch) {
  const tts = new MsEdgeTTS();
  let timer;
  const work = (async () => {
    await tts.setMetadata(voice, OUTPUT_FORMAT.AUDIO_24KHZ_48KBITRATE_MONO_MP3);
    const { audioStream } = tts.toStream(escape(text), { rate: `${signed(rate)}%`, pitch: `${signed(pitch)}Hz` });
    const chunks = [];
    for await (const chunk of audioStream) chunks.push(chunk);
    if (!chunks.length) throw new Error("пустой ответ");
    return Buffer.concat(chunks);
  })();
  const timeout = new Promise((_, reject) => (timer = setTimeout(() => reject(new Error("таймаут")), 90000)));
  try {
    return await Promise.race([work, timeout]);
  } finally {
    clearTimeout(timer);
    tts.close();
  }
}

createServer(async (req, res) => {
  if (req.method !== "POST") return send(res, 200, page, "text/html; charset=utf-8");
  if (req.url !== "/tts" || req.headers["content-type"] !== "application/json") return send(res, 400, "неверный запрос");
  let text, voice, rate, pitch;
  try {
    const parts = [];
    let size = 0;
    for await (const part of req) {
      if ((size += part.length) > 40000) return send(res, 413, "слишком длинный текст");
      parts.push(part);
    }
    const data = JSON.parse(Buffer.concat(parts).toString("utf8"));
    text = String(data.text).slice(0, 3000).trim();
    voice = data.voice;
    rate = clamp(data.rate, -50, 100);
    pitch = clamp(data.pitch, -50, 50);
    if (!text || !voices.has(voice)) throw new Error();
  } catch {
    return send(res, 400, "неверный запрос");
  }
  if (busy >= 2) return send(res, 503, "сервер занят");
  busy++;
  try {
    send(res, 200, await speak(text, voice, rate, pitch), "audio/mpeg");
  } catch (error) {
    console.error("Ошибка:", error?.message ?? error);
    send(res, 502, "сервис голосов не ответил");
  } finally {
    busy--;
  }
}).listen(process.env.PORT || 10000, "0.0.0.0", () => console.log("Сервер запущен"));
