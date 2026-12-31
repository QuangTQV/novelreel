"""Giọng đọc: edge (miễn phí, không chính thức), openai hoặc máy chủ kiểu OpenAI, elevenlabs. Ghi kèm mốc từng từ nếu có."""

import asyncio
import json
import logging
import re
import time
from pathlib import Path

import httpx

from . import config, stop

log = logging.getLogger("novelreel.tts")
DEFAULTS = {"vi": "vi-VN-NamMinhNeural", "en": "en-US-AndrewNeural", "ja": "ja-JP-KeitaNeural", "zh": "zh-CN-YunxiNeural", "ko": "ko-KR-InJoonNeural",
            "fr": "fr-FR-HenriNeural", "de": "de-DE-ConradNeural", "es": "es-ES-AlvaroNeural", "th": "th-TH-NiwatNeural", "id": "id-ID-ArdiNeural"}
NAMES = {"vi": ("việt", "vietnam"), "en": ("anh", "english"), "ja": ("nhật", "japan", "日本"), "zh": ("trung", "chinese", "中文"), "ko": ("hàn", "korea", "한국"),
         "fr": ("pháp", "french"), "de": ("đức", "german"), "es": ("tây ban nha", "spanish"), "th": ("thái", "thai"), "id": ("indonesia",)}


def code(language: str) -> str:
    text = language.lower().strip()
    return text[:2] if text[:2] in NAMES and len(text) in (2, 5) else next((c for c, names in NAMES.items() if any(n in text for n in names)), "vi")


def voices() -> list[dict]:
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


def edge(text: str, path: Path, voice: str, language: str) -> list:
    asked = re.sub(r"[^\d+-]", "", config.get("VOICE_SPEED", "+0")) or "+0"
    speed = f"{max(-50, min(100, int(asked or 0))):+d}%"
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


ENGINES = {"edge": edge, "openai": openai, "elevenlabs": elevenlabs}


def spoken(text: str) -> str:
    """Bỏ ký hiệu mà giọng đọc hay đọc thành tiếng."""
    text = re.sub(r"[*_#~`|<>\[\]{}\\]+", " ", text)
    return " ".join(re.sub(r"[-=•◆◇■□★☆※]{2,}|[◆◇■□★☆※]", " ", text).split())


def speak(text: str, path: Path, voice: str = "", language: str = "tiếng Việt") -> None:
    """Ghi path (mp3) và path.json (mốc từng từ, có thể rỗng). Chỉ hiện ra khi đã xong trọn vẹn."""
    engine = config.get("VOICE_ENGINE", "edge")
    partial = path.with_suffix(".part")
    try:
        words = ENGINES.get(engine, edge)(spoken(text), partial, voice, language)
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
