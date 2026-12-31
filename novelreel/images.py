"""Vẽ tranh từng cảnh, kèm tranh gốc của nhân vật làm mẫu. Chỉ dùng MỘT nguồn cho cả video vì mỗi nguồn vẽ một kiểu."""

import base64
import io
import logging
import re
import secrets
import time

import httpx
from PIL import Image

from . import config, project, stop
from .story import small

log = logging.getLogger("novelreel.images")


class NotReady(RuntimeError):
    """Chưa có khóa, khóa sai hoặc hết tiền: vẽ tiếp cũng vô ích."""


def _uri(data: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(data).decode()


def _call(url: str, headers: dict, **options) -> dict:
    """Gọi API, chờ và thử lại khi máy chủ bận."""
    for attempt in range(5):
        stop.check()
        try:
            reply = httpx.post(url, headers=headers, timeout=300, **options)
        except httpx.TransportError as error:
            if attempt == 4:
                raise RuntimeError(f"Mất kết nối tới nguồn vẽ tranh ({type(error).__name__})") from None
            reply = None
        if reply is not None and reply.status_code not in (429, 500, 502, 503, 504):
            break
        if attempt < 4:
            log.info("Nguồn vẽ tranh đang bận, chờ rồi thử lại")
            for _ in range(20 * (attempt + 1)):
                stop.check()
                time.sleep(WAIT)
    if reply.status_code in (401, 402, 403):
        raise NotReady(f"Nguồn vẽ tranh từ chối (lỗi {reply.status_code}): kiểm tra khóa và số dư. {_message(reply)}")
    if reply.status_code >= 400:
        raise RuntimeError(f"Lỗi {reply.status_code}: {_message(reply)}")
    return reply.json()


WAIT = 1.0


def _message(reply: httpx.Response) -> str:
    return re.sub(r"\s+", " ", reply.text)[:200]


def _fetch(item: dict) -> bytes:
    """Ảnh trả về dạng base64, data URI hoặc link."""
    if item.get("b64_json"):
        return base64.b64decode(item["b64_json"])
    url = str(item.get("url") or "")
    if url.startswith("data:"):
        return base64.b64decode(url.split(",", 1)[1])
    if not url.startswith("https://"):
        raise RuntimeError("Nguồn vẽ tranh không trả về ảnh")
    with httpx.stream("GET", url, follow_redirects=True, timeout=120) as reply:
        reply.raise_for_status()
        data = b""
        for chunk in reply.iter_bytes():
            data += chunk
            if len(data) > 60_000_000:
                raise RuntimeError("Ảnh trả về quá lớn")
    return data


def _key(name: str) -> str:
    key = config.get(name)
    if not key:
        raise NotReady(f"Chưa có {name}. Vào Cài đặt để dán khóa, hoặc tự đưa ảnh vào từng cảnh")
    return key


def agnes(prompt: str, refs: list[bytes], tall: bool) -> bytes:
    # Cách gửi tranh mẫu tham khảo lcy362/agnes-video-generator (MIT)
    body = {"model": config.get("AGNES_IMAGE_MODEL", "agnes-image-2.5-flash"), "prompt": prompt, "size": "864x1536" if tall else "1536x864", "n": 1}
    if refs:
        body["extra_body"] = {"response_format": "url", "image": [_uri(r) for r in refs]}
    return _fetch(_call("https://apihub.agnes-ai.com/v1/images/generations", {"Authorization": f"Bearer {_key('AGNES_API_KEY')}"}, json=body)["data"][0])


def fal(prompt: str, refs: list[bytes], tall: bool) -> bytes:
    model = config.get("FAL_MODEL", "fal-ai/flux-2/klein/9b")
    body = {"prompt": prompt, "image_size": {"width": 864, "height": 1536} if tall else {"width": 1536, "height": 864}, "output_format": "jpeg"}
    if refs:
        body["image_urls"] = [_uri(r) for r in refs]
    reply = _call(f"https://fal.run/{model}{'/edit' if refs else ''}", {"Authorization": f"Key {_key('FAL_KEY')}"}, json=body)
    if any(reply.get("has_nsfw_concepts") or []):
        raise RuntimeError("Nguồn vẽ tranh chặn cảnh này, hãy tả nhẹ hơn")
    return _fetch(reply["images"][0])


def gemini(prompt: str, refs: list[bytes], tall: bool) -> bytes:
    model = config.get("GEMINI_IMAGE_MODEL", "gemini-nano-banana-3")
    body = {"contents": [{"parts": [*({"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(r).decode()}} for r in refs), {"text": prompt}]}],
            "generationConfig": {"responseModalities": ["TEXT", "IMAGE"], "imageConfig": {"aspectRatio": "9:16" if tall else "16:9"}}}
    reply = _call(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", {"x-goog-api-key": _key("GEMINI_API_KEY")}, json=body)
    for part in ((reply.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []:
        if data := (part.get("inlineData") or part.get("inline_data") or {}).get("data"):
            return base64.b64decode(data)
    raise RuntimeError("Gemini không trả về ảnh, có thể cảnh bị chặn. Hãy tả nhẹ hơn")


def openai(prompt: str, refs: list[bytes], tall: bool) -> bytes:
    """OpenAI, hoặc dịch vụ bất kỳ có API ảnh kiểu OpenAI (đổi địa chỉ)."""
    base = config.reachable(config.get("OPENAI_IMAGE_URL", "https://api.openai.com/v1")).rstrip("/")
    headers = {"Authorization": f"Bearer {_key('OPENAI_API_KEY')}"}
    fields = {"model": config.get("OPENAI_IMAGE_MODEL", "gpt-image-2"), "prompt": prompt, "size": "1024x1536" if tall else "1536x1024", "n": "1"}
    if refs:
        files = [("image[]", (f"{n}.jpg", r, "image/jpeg")) for n, r in enumerate(refs)]
        return _fetch(_call(f"{base}/images/edits", headers, data=fields, files=files)["data"][0])
    return _fetch(_call(f"{base}/images/generations", headers, json={**fields, "n": 1})["data"][0])


SOURCES = {"agnes": agnes, "fal": fal, "gemini": gemini, "openai": openai}
KEYS = {"agnes": "AGNES_API_KEY", "fal": "FAL_KEY", "gemini": "GEMINI_API_KEY", "openai": "OPENAI_API_KEY"}


def source() -> str:
    """Nguồn đã chọn, hoặc nguồn đầu tiên đã có khóa. Rỗng nếu chưa có."""
    chosen = config.get("IMAGE_SOURCE")
    if chosen in SOURCES:
        return chosen
    return next((name for name, key in KEYS.items() if config.get(key)), "")


def most() -> int:
    """Số tranh mẫu tối đa mỗi cảnh. fal tính tiền cả tranh mẫu nên nhiều hơn thì đắt hơn."""
    try:
        return min(4, max(0, int(config.get("REFERENCES", "3"))))
    except ValueError:
        return 3


def cost(data: dict) -> dict:
    """Số tranh còn phải vẽ và tiền ước tính (chỉ fal có bảng giá rõ: 0,011 USD mỗi megapixel, tính cả tranh mẫu)."""
    left = [s for s in data["scenes"] if not s["picture"] and not s["original"]]
    usd = None
    if source() == "fal" and config.get("FAL_MODEL", "fal-ai/flux-2/klein/9b") == "fal-ai/flux-2/klein/9b":
        usd = round(sum(0.011 * (1.33 + len(references(data, s)[0])) for s in left), 2)
    return {"left": len(left), "usd": usd, "source": source()}


def references(data: dict, scene: dict) -> tuple[list[dict], list[str]]:
    """(tranh mẫu, chú thích từng tranh). Không có nhân vật nào có mẫu thì lấy một tranh gốc để giữ nét vẽ."""
    art = {a["id"]: a for a in data["art"]}
    people = {p["name"]: p for p in data["people"]}
    chosen, notes = [], []
    for name in scene["people"]:
        picture = art.get(people.get(name, {}).get("art"))
        if not picture or len(chosen) >= most():
            continue
        if picture in chosen:  # hai người cùng một tranh
            notes[chosen.index(picture)] += f" and {name}"
        else:
            chosen.append(picture)
            others = "" if len(picture["who"]) < 2 else f" (the picture also shows other people; {name} looks like: {people[name].get('look', '')[:160]})"
            notes.append(f"shows the character {name}{others}")
    if not chosen and most():
        plain = [a for a in data["art"] if not a.get("text")]
        if plain:
            chosen, notes = [plain[0]], ["shows only the art style to imitate; do not copy its characters"]
    return chosen, notes


STYLE = "polished Japanese light novel illustration, clean line art, soft cel shading, expressive anime characters, cinematic lighting"


def describe(data: dict, scene: dict, notes: list[str]) -> str:
    people = {p["name"]: p for p in data["people"]}
    place = next((p for p in data["places"] if p["name"] == scene["place"]), None)
    lines = [f"Reference image {n} {note}." for n, note in enumerate(notes, 1)]
    if notes:
        lines.append("Keep each character's face, hairstyle, hair color, eye color and outfit identical to their reference, but draw a new pose, expression and composition for this scene.")
    lines.append(f"Scene: {scene['image']}")
    lines += [f"{name}: {people[name]['look']}" for name in scene["people"] if people.get(name, {}).get("look")]
    if place and place.get("look"):
        lines.append(f"Location, {place['name']}: {place['look']}")
    lines.append(f"Art style: {data['style'] or STYLE}.")
    lines.append("A single full-frame illustration. No text, no letters, no speech bubbles, no watermark, no panels, no border.")
    return "\n".join(lines)


def checked(data: bytes) -> bytes:
    """Đổi về JPEG; ảnh hỏng hoặc đen thui (bị chặn) thì báo lỗi."""
    try:
        picture = Image.open(io.BytesIO(data)).convert("RGB")
    except (OSError, ValueError):
        raise RuntimeError("Ảnh nhận về bị hỏng") from None
    if max(high for _, high in picture.getextrema()) < 12:
        raise RuntimeError("Nguồn vẽ tranh trả về ảnh đen, có thể cảnh bị chặn. Hãy tả nhẹ hơn")
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=94)
    return out.getvalue()


def paint(key: str, prompt: str, art: list[dict]) -> bytes:
    name = source()
    if not name:
        raise NotReady("Chưa có nguồn vẽ tranh. Vào Cài đặt để dán khóa, hoặc tự đưa ảnh vào từng cảnh")
    data = project.load(key)
    refs = [small((project.folder(key) / "art" / a["file"]).read_bytes(), 1024) for a in art]
    return checked(SOURCES[name](prompt, refs, data["shape"] == "tall"))


def keep(key: str, number: int, picture: bytes) -> None:
    """Đặt ảnh cho một cảnh, bỏ ảnh cũ."""
    base = project.folder(key) / "pictures"
    name = f"{number:04d}-{secrets.token_hex(3)}.jpg"
    old = []

    def change(p):
        scene = next((s for s in p["scenes"] if s["id"] == number), None)
        if not scene:
            raise ValueError("Không có cảnh này")
        old.append(scene["picture"])
        (base / name).write_bytes(picture)
        scene.update(picture=name, original=0, error="")

    project.edit(key, change)
    if old[0]:
        (base / old[0]).unlink(missing_ok=True)


def portraits(key: str) -> None:
    """Người xuất hiện nhiều lần mà chưa có tranh gốc thì vẽ một tranh chân dung trước, rồi dùng làm mẫu cho mọi cảnh."""
    data = project.load(key)
    waiting = [s for s in data["scenes"] if not s["picture"] and not s["original"]]
    for person in data["people"]:
        times = sum(person["name"] in s["people"] for s in waiting)
        if person.get("art") or times < 2 or not most():
            continue
        log.info("Đang vẽ chân dung mẫu: %s", person["name"])
        style = next((a for a in data["art"] if not a.get("text") and not a.get("made")), None)
        prompt = "\n".join([*(["Reference image 1 shows only the art style to imitate; do not copy its characters."] if style else []),
                            f"Character reference illustration of one person, {person['name']}: {person.get('look') or person.get('role', '')}",
                            "Upper body, facing the viewer, neutral expression, plain light background, full outfit clearly visible.",
                            f"Art style: {data['style'] or STYLE}.", "No text, no letters, no watermark, only one person."])
        try:
            picture = paint(key, prompt, [style] if style else [])
        except NotReady:
            raise
        except RuntimeError as error:
            log.warning("Chưa vẽ được chân dung %s: %s", person["name"], error)
            continue
        record = project.add_art(key, picture, person["name"])

        def change(p):
            next(a for a in p["art"] if a["id"] == record["id"]).update(who=[person["name"]], made=True, seen=True, solo=True, about=f"Chân dung mẫu của {person['name']}")
            for q in p["people"]:
                if q["name"] == person["name"]:
                    q["art"] = record["id"]

        project.edit(key, change)


def draw(key: str, only: list[int] | None = None) -> int:
    """Vẽ các cảnh chưa có tranh, hoặc vẽ lại những cảnh được chọn. Trả về số cảnh lỗi."""
    if not source():
        raise NotReady("Chưa có nguồn vẽ tranh. Vào Cài đặt để dán khóa, hoặc tự đưa ảnh vào từng cảnh")
    if only is None:
        portraits(key)
    data = project.load(key)
    todo = [s for s in data["scenes"] if (s["id"] in only if only is not None else not s["picture"] and not s["original"])]
    done, failed, refused = [], [], []

    def one(scene: dict) -> None:
        if refused or len(failed) >= 5 and not done:  # hỏng hết thì dừng, khỏi tốn tiền
            return
        art, notes = references(data, scene)
        try:
            keep(key, scene["id"], paint(key, describe(data, scene, notes), art))
            done.append(scene["id"])
        except NotReady as error:
            refused.append(error)
            return
        except Exception as error:  # một cảnh lỗi không được làm hỏng cả lượt
            text = str(error) if isinstance(error, (RuntimeError, ValueError)) else type(error).__name__
            failed.append(text)
            project.edit(key, lambda p: [s.update(error=text[:300]) for s in p["scenes"] if s["id"] == scene["id"]])
        log.info("Đang vẽ tranh %s/%s", len(done) + len(failed), len(todo))

    log.info("Đang vẽ tranh 0/%s", len(todo))
    stop.each(one, todo, 3)
    if refused:
        raise refused[0]
    if failed and not done:
        raise RuntimeError(f"Không vẽ được tranh nào. {failed[-1]}")
    return len(failed)
