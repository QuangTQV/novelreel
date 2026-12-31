"""Giọng đọc: edge (miễn phí, không chính thức), google (Chirp 3 HD), vieneu (máy chủ trên máy bạn), openai, elevenlabs. Ghi kèm mốc từng từ nếu có."""

import asyncio
import base64
import json
import logging
import re
import threading
import time
from pathlib import Path

import httpx

from . import book, config, stop
from . import vieneu as server

log = logging.getLogger("novelreel.tts")
DEFAULTS = {"vi": "vi-VN-NamMinhNeural", "en": "en-US-AndrewNeural", "ja": "ja-JP-KeitaNeural", "zh": "zh-CN-YunxiNeural", "ko": "ko-KR-InJoonNeural",
            "fr": "fr-FR-HenriNeural", "de": "de-DE-ConradNeural", "es": "es-ES-AlvaroNeural", "th": "th-TH-NiwatNeural", "id": "id-ID-ArdiNeural"}
NAMES = {"vi": ("việt", "vietnam"), "en": ("anh", "english"), "ja": ("nhật", "japan", "日本"), "zh": ("trung", "chinese", "中文"), "ko": ("hàn", "korea", "한국"),
         "fr": ("pháp", "french"), "de": ("đức", "german"), "es": ("tây ban nha", "spanish"), "th": ("thái", "thai"), "id": ("indonesia",)}


def code(language: str) -> str:
    text = language.lower().strip()
    return text[:2] if text[:2] in NAMES and len(text) in (2, 5) else next((c for c, names in NAMES.items() if any(n in text for n in names)), "vi")


def voices(language: str) -> list[dict]:
    """[{name, gender}] của nguồn giọng đang chọn, đúng ngôn ngữ."""
    short, engine = code(language), config.get("VOICE_ENGINE", "edge")
    if engine == "edge":
        return [v for v in _edge_voices() if v["locale"].startswith(short)]
    if engine == "google" and config.get("GOOGLE_TTS_KEY"):
        found = _google("GET", "voices", params={"languageCode": DEFAULTS[short][:5]}).get("voices", [])
        return sorted(({"name": v["name"], "gender": v.get("ssmlGender", "").title()} for v in found), key=lambda v: ("Chirp3-HD" not in v["name"], v["name"]))
    if engine == "vieneu":
        return _vieneu_voices()
    return []


def _edge_voices() -> list[dict]:
    """[{name, locale, gender}] của Edge, lưu lại 30 ngày."""
    path = config.data_dir() / "voices.json"
    if not path.exists() or time.time() - path.stat().st_mtime > 30 * 86400:
        import edge_tts

        found = asyncio.run(edge_tts.list_voices())
        path.write_text(json.dumps([{"name": v["ShortName"], "locale": v["Locale"], "gender": v["Gender"]} for v in found]), encoding="utf-8")
    return json.loads(path.read_text(encoding="utf-8"))


async def _stream(text: str, path: Path, voice: str, speed: str) -> list:
    import edge_tts

    words = []
    with path.open("wb") as audio:
        async for event in edge_tts.Communicate(text, voice, rate=speed, boundary="WordBoundary").stream():
            if event["type"] == "audio":
                audio.write(event["data"])
            elif event["type"] == "WordBoundary":  # đơn vị 100 nano giây
                words.append([event["text"], event["offset"] / 1e7, (event["offset"] + event["duration"]) / 1e7])
    return words


def _rate() -> int:
    asked = re.sub(r"[^\d+-]", "", config.get("VOICE_SPEED", "+0"))
    return max(-50, min(100, int(asked))) if re.fullmatch(r"[+-]?\d+", asked) else 0


def edge(text: str, path: Path, voice: str, language: str) -> list:
    voice = voice if voice.endswith("Neural") else ""  # tên giọng còn lại từ nguồn khác
    speed = f"{_rate():+d}%"
    for attempt in range(7):
        stop.check()
        try:
            return asyncio.run(asyncio.wait_for(_stream(text, path, voice or DEFAULTS[code(language)], speed), 120))
        except Exception:  # dịch vụ thỉnh thoảng ngắt kết nối
            if attempt == 6:
                raise
            for _ in range(min(30, 4 * (attempt + 1))):
                stop.check()
                time.sleep(1)
    return []


def openai(text: str, path: Path, voice: str, language: str) -> list:
    base = config.reachable(config.get("OPENAI_TTS_URL", "https://api.openai.com/v1")).rstrip("/")
    key = config.get("OPENAI_API_KEY")
    if not key and "api.openai.com" in base:
        raise RuntimeError("Chưa có OPENAI_API_KEY cho giọng đọc")
    reply = httpx.post(f"{base}/audio/speech", timeout=180, headers={"Authorization": f"Bearer {key}"} if key else {},
                       json={"model": config.get("OPENAI_TTS_MODEL", "gpt-4o-mini-tts"), "voice": voice or "onyx", "input": text})
    path.write_bytes(reply.raise_for_status().content)
    return []


def elevenlabs(text: str, path: Path, voice: str, language: str) -> list:
    key, voice = config.get("ELEVENLABS_API_KEY"), voice or config.get("ELEVENLABS_VOICE_ID")
    if not key or not voice:
        raise RuntimeError("Cần ELEVENLABS_API_KEY và mã giọng")
    reply = httpx.post(f"https://api.elevenlabs.io/v1/text-to-speech/{voice}", headers={"xi-api-key": key}, timeout=180,
                       json={"text": text, "model_id": config.get("ELEVENLABS_MODEL", "eleven_flash_v2_5")})
    path.write_bytes(reply.raise_for_status().content)
    return []


def in_pieces(fetch, text: str, path: Path, speed: float = 1) -> list:
    """Đọc từng cụm câu rồi nối lại, để biết đúng giờ của từng câu dù dịch vụ không báo mốc. Trong một câu thì chia theo số chữ."""
    from . import render

    pieces = [p for p in book.sentences(text, short=60) if re.search(r"\w", p)]
    files, words, clock = [], [], 0.0
    try:
        for n, piece in enumerate(pieces):
            stop.check()
            part = path.with_name(f"{path.stem}-{n}.piece")
            files.append(part)
            part.write_bytes(fetch(piece.strip()))
            length = render.seconds_of(part)
            for word in re.finditer(r"[\u3040-\u30ff\u3400-\u9fff]|[^\s\u3040-\u30ff\u3400-\u9fff]+", piece):
                words.append([word.group(), clock + length * word.start() / len(piece), clock + length * word.end() / len(piece)])
            clock += length + GAP
        inputs = [arg for part in files for arg in ("-i", part)]
        chain = "".join(f"[{n}:a]aresample=48000,aformat=channel_layouts=mono,apad=pad_dur={GAP}[a{n}];" for n in range(len(files)))
        render.ffmpeg(*inputs, "-filter_complex", chain + "".join(f"[a{n}]" for n in range(len(files))) + f"concat=n={len(files)}:v=0:a=1" + (f",atempo={speed:.3f}" if speed != 1 else "") + "[a]", "-map", "[a]", "-b:a", "128k", "-f", "mp3", path)
    finally:
        for part in files:
            part.unlink(missing_ok=True)
    return [[word, a / speed, b / speed] for word, a, b in words]


GAP = 0.15  # giây nghỉ giữa các cụm câu


def _google(method: str, action: str, **more) -> dict:
    key = config.get("GOOGLE_TTS_KEY")
    if not key:
        raise RuntimeError("Chưa có khóa Google Cloud Text-to-Speech")
    reply = httpx.request(method, f"https://texttospeech.googleapis.com/v1/{action}", headers={"x-goog-api-key": key}, timeout=120, **more)
    if reply.status_code >= 400:
        try:
            why = reply.json()["error"]["message"]
        except (ValueError, KeyError, TypeError):
            why = f"lỗi {reply.status_code}"
        raise RuntimeError(f"Google Text-to-Speech: {str(why)[:200]}")
    return reply.json()


def google(text: str, path: Path, voice: str, language: str) -> list:
    locale = DEFAULTS[code(language)][:5]
    voice = voice if re.match(r"[a-z]{2,3}-[A-Z]{2}-", voice) and not voice.endswith("Neural") else f"{locale}-Chirp3-HD-Charon"
    audio = {"audioEncoding": "MP3", "speakingRate": round(1 + _rate() / 100, 2)}
    return in_pieces(lambda piece: base64.b64decode(_google("POST", "text:synthesize", json={
        "input": {"text": piece}, "voice": {"languageCode": "-".join(voice.split("-")[:2]), "name": voice}, "audioConfig": audio})["audioContent"]), text, path)


ONE_AT_A_TIME = threading.Lock()


def _vieneu_url() -> str:
    return config.reachable(config.get("VIENEU_URL", "http://127.0.0.1:8000/v1")).rstrip("/")


def _vieneu_voices() -> list[dict]:
    """Danh sách giọng được lưu lại để xem trang dự án không phải mở máy chủ."""
    kept = config.data_dir() / "vieneu-voices.json"
    if kept.exists() and server.ready():
        return json.loads(kept.read_text(encoding="utf-8"))
    server.ensure(_vieneu_url())
    found = httpx.get(f"{_vieneu_url()}/voices", timeout=10).raise_for_status().json().get("data", [])
    found = [{"id": v} if isinstance(v, str) else v for v in found]
    out = [{"name": v.get("id") or v.get("name"), "gender": str(v.get("gender") or "").title(), "about": str(v.get("description") or "")} for v in found if v.get("id") or v.get("name")]
    if out:
        kept.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


def vieneu(text: str, path: Path, voice: str, language: str) -> list:
    body = {"model": config.get("VIENEU_MODEL", "vieneu-v3-turbo"), "response_format": "wav"}
    if voice and not voice.endswith("Neural") and "Chirp" not in voice:
        body["voice"] = voice

    def fetch(piece):
        with ONE_AT_A_TIME:  # trên CPU máy chủ chỉ đọc được một câu mỗi lúc
            return httpx.post(f"{_vieneu_url()}/audio/speech", timeout=600, json={**body, "input": piece}).raise_for_status().content

    server.ensure(_vieneu_url())
    try:
        return in_pieces(fetch, text, path, 1 + _rate() / 100)  # máy chủ không có tham số tốc độ
    except httpx.ConnectError:
        raise RuntimeError(f"Không nối được máy chủ VieNeu-TTS ở {_vieneu_url()}. Hãy bấm Cài giọng VieNeu trong Cài đặt") from None


ENGINES = {"edge": edge, "google": google, "vieneu": vieneu, "openai": openai, "elevenlabs": elevenlabs}


def spoken(text: str) -> str:
    """Bỏ ký hiệu mà giọng đọc hay đọc thành tiếng."""
    text = re.sub(r"[*_#~`|<>\[\]{}\\]+", " ", text)
    return " ".join(re.sub(r"[-=•◆◇■□★☆※]{2,}|[◆◇■□★☆※]", " ", text).split())


def pronounce(text: str, says: str) -> tuple[str, list[tuple[int, int, str]]]:
    """Thay tên riêng bằng cách đọc, theo các dòng `Kirito = Ki ri tô`. Trả về (chữ để đọc, [(từ, tới, chữ gốc)])."""
    table = {a.strip().lower(): b.strip() for a, sep, b in (line.partition("=") for line in (says or "").splitlines()) if sep and a.strip() and b.strip()}
    if not table:
        return text, []
    names = "|".join(re.escape(n) for n in sorted(table, key=len, reverse=True))
    out, spans, last = "", [], 0
    for found in re.finditer(rf"(?<!\w)(?:{names})(?!\w)", text, re.I):
        out += text[last:found.start()]
        spans.append((len(out), len(out) + len(table[found.group().lower()]), found.group()))
        out += table[found.group().lower()]
        last = found.end()
    return out + text[last:], spans


def restore(words: list, said: str, spans: list) -> list:
    """Đổi mốc giờ của chữ để đọc về chữ gốc, cho phụ đề hiện đúng tên."""
    out, at, low, open_span = [], 0, said.lower(), None
    for word, start, end in words:
        found = low.find(word.lower(), at)
        if found < 0 or found - at > 60:
            continue
        at = found + len(word)
        span = next((s for s in spans if s[0] <= found < s[1]), None)
        if span and span == open_span:
            out[-1][2] = end
        else:
            out.append([span[2] if span else word, start, end])
        open_span = span
    return out


def speak(text: str, path: Path, voice: str = "", language: str = "tiếng Việt", says: str = "") -> None:
    """Ghi path (mp3) và path.json (mốc từng từ, có thể rỗng). Chỉ hiện ra khi đã xong trọn vẹn."""
    engine = config.get("VOICE_ENGINE", "edge")
    partial = path.with_suffix(".part")
    said, spans = pronounce(spoken(text), says)
    try:
        words = ENGINES.get(engine, edge)(said, partial, voice, language)
        words = restore(words, said, spans) if spans else words
    except httpx.HTTPStatusError as error:
        raise RuntimeError(f"Giọng đọc {engine} lỗi {error.response.status_code}") from None
    except (stop.Stopped, RuntimeError):
        raise
    except Exception as error:
        raise RuntimeError(f"Không tạo được giọng đọc {engine} ({type(error).__name__}), hãy thử lại") from None
    if not partial.exists() or partial.stat().st_size < 200:
        raise RuntimeError("Giọng đọc trả về file rỗng. Kiểm tra giọng có đúng ngôn ngữ của lời đọc không")
    path.with_suffix(".json").write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")
    partial.replace(path)
