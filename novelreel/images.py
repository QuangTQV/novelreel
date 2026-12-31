"""Vẽ tranh từng cảnh, kèm tranh gốc của nhân vật làm mẫu. Chỉ dùng MỘT nguồn cho cả video vì mỗi nguồn vẽ một kiểu."""

import base64
import io
import logging
import re
import secrets
import time
from pathlib import Path

import httpx
from PIL import Image

from . import config, project, remote, stop
from .story import ask, look_at, reuse, small, soften

log = logging.getLogger("novelreel.images")


class NotReady(RuntimeError):
    """Chưa có khóa, khóa sai hoặc hết tiền: vẽ tiếp cũng vô ích."""


class Blocked(RuntimeError):
    """Dịch vụ từ chối nội dung của riêng cảnh này."""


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
        if reply is not None and reply.status_code == 429 and re.search(r"daily free allocation|\b3036\b", reply.text):
            raise NotReady("Đã hết hạn mức miễn phí hôm nay của Cloudflare. Hạn mức mở lại lúc 7 giờ sáng (giờ Việt Nam), lúc đó bấm Vẽ để làm tiếp")
        if reply is not None and reply.status_code not in (429, 500, 502, 503, 504):
            break
        if attempt < 4:
            log.info("Nguồn vẽ tranh đang bận, chờ rồi thử lại")
            for _ in range(20 * (attempt + 1)):
                stop.check()
                time.sleep(WAIT)
    if reply.status_code in (401, 402, 403):
        raise NotReady(f"Nguồn vẽ tranh từ chối (lỗi {reply.status_code}): kiểm tra khóa và số dư. {_message(reply)}")
    if reply.status_code == 400 and re.search(r"flagged|\b3030\b|safety|content.policy|moderation", reply.text, re.I):
        raise Blocked("Nguồn vẽ tranh chặn cảnh này. Hãy bấm AI sửa hoặc tả nhẹ hơn rồi vẽ lại")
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


FAL = "fal-ai/flux-2/klein/9b"


def fal(prompt: str, refs: list[bytes], tall: bool) -> bytes:
    model = config.get("FAL_MODEL", FAL)
    newer = "flux-3/" in model  # đường dẫn của FLUX 3 khác FLUX.2
    body = {"prompt": prompt, "image_size": {"width": 864, "height": 1536} if tall else {"width": 1536, "height": 864}, "output_format": "jpeg"}
    if refs:
        body["image_urls"] = [_uri(r) for r in refs]
    if newer:
        body["enable_prompt_expansion"] = False  # không để dịch vụ viết lại ngoại hình nhân vật
    path = ("/edit-image" if refs else "/text-to-image") if newer else "/edit" if refs else ""
    reply = _call(f"https://fal.run/{model}{path}", {"Authorization": f"Key {_key('FAL_KEY')}"}, json=body)
    if any(reply.get("has_nsfw_concepts") or []):
        raise Blocked("Nguồn vẽ tranh chặn cảnh này, hãy tả nhẹ hơn")
    return _fetch(reply["images"][0])


def cloudflare(prompt: str, refs: list[bytes], tall: bool) -> bytes:
    """Workers AI. Mọi trường đều gửi dạng multipart, tranh mẫu phải nhỏ hơn 512x512."""
    token, account = _key("CLOUDFLARE_API_TOKEN"), _key("CLOUDFLARE_ACCOUNT_ID")
    if not re.fullmatch(r"[0-9a-fA-F]{32}", account):
        raise NotReady("Account ID của Cloudflare phải là 32 ký tự gồm số và chữ a-f")
    fields = {"prompt": prompt, "width": "864" if tall else "1536", "height": "1536" if tall else "864"}
    files = [(name, (None, value)) for name, value in fields.items()] + [(f"input_image_{n}", (f"{n}.jpg", small(r, 511), "image/jpeg")) for n, r in enumerate(refs[:4])]
    model = config.get("CLOUDFLARE_MODEL", "@cf/black-forest-labs/flux-2-klein-4b")
    reply = _call(f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{model}", {"Authorization": f"Bearer {token}"}, files=files)
    return _fetch({"b64_json": (reply.get("result") or {}).get("image")})


def gemini(prompt: str, refs: list[bytes], tall: bool) -> bytes:
    model = config.get("GEMINI_IMAGE_MODEL", "gemini-nano-banana-3")
    body = {"contents": [{"parts": [*({"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(r).decode()}} for r in refs), {"text": prompt}]}],
            "generationConfig": {"responseModalities": ["TEXT", "IMAGE"], "imageConfig": {"aspectRatio": "9:16" if tall else "16:9"}}}
    reply = _call(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", {"x-goog-api-key": _key("GEMINI_API_KEY")}, json=body)
    for part in ((reply.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []:
        if data := (part.get("inlineData") or part.get("inline_data") or {}).get("data"):
            return base64.b64decode(data)
    raise Blocked("Gemini không trả về ảnh, có thể cảnh bị chặn. Hãy tả nhẹ hơn")


def openai(prompt: str, refs: list[bytes], tall: bool) -> bytes:
    """OpenAI, hoặc dịch vụ bất kỳ có API ảnh kiểu OpenAI (đổi địa chỉ)."""
    return _openai_style(config.get("OPENAI_IMAGE_URL", "https://api.openai.com/v1"), {"Authorization": f"Bearer {_key('OPENAI_API_KEY')}"},
                         config.get("OPENAI_IMAGE_MODEL", "gpt-image-2"), prompt, refs, tall)


def local(prompt: str, refs: list[bytes], tall: bool) -> bytes:
    """Máy chủ vẽ tranh trên máy bạn hoặc trong mạng nhà, có API kiểu OpenAI."""
    base = config.get("LOCAL_IMAGE_URL")
    if not base:
        raise NotReady("Chưa có địa chỉ máy chủ vẽ tranh. Vào Cài đặt để điền")
    return _openai_style(base, {}, config.get("LOCAL_IMAGE_MODEL"), prompt, refs, tall)


def _openai_style(base: str, headers: dict, model: str, prompt: str, refs: list[bytes], tall: bool) -> bytes:
    base = config.reachable(base).rstrip("/")
    fields = {"prompt": prompt, "size": "1024x1536" if tall else "1536x1024", "n": "1", **({"model": model} if model else {})}
    if quality := config.get("OPENAI_IMAGE_QUALITY"):
        fields["quality"] = quality
    if refs:
        files = [("image[]", (f"{n}.jpg", r, "image/jpeg")) for n, r in enumerate(refs)]
        return _fetch(_call(f"{base}/images/edits", headers, data=fields, files=files)["data"][0])
    return _fetch(_call(f"{base}/images/generations", headers, json={**fields, "n": 1})["data"][0])


SOURCES = {"agnes": agnes, "cloudflare": cloudflare, "fal": fal, "gemini": gemini, "openai": openai, "local": local}  # kaggle vẽ theo lô, xem draw()
KEYS = {"agnes": "AGNES_API_KEY", "cloudflare": "CLOUDFLARE_API_TOKEN", "fal": "FAL_KEY", "gemini": "GEMINI_API_KEY", "openai": "OPENAI_API_KEY", "kaggle": "KAGGLE_API_TOKEN", "local": "LOCAL_IMAGE_URL"}


FREE = "cloudflare,agnes,local"  # tự chuyển sang được mà không tốn tiền. Kaggle cấm dùng thương mại nên không tự chọn
SPENT: dict[str, str] = {}  # nguồn từ chối vẽ -> ngày (UTC) bị từ chối; hạn mức miễn phí tính theo ngày UTC


def spent(name: str) -> bool:
    return SPENT.get(name) == time.strftime("%Y-%m-%d", time.gmtime())


def source() -> str:
    """Nguồn đã chọn, hoặc nguồn đầu tiên đã có khóa. Nguồn đó hết lượt thì sang nguồn dự phòng có khóa. Rỗng nếu chưa có."""
    chosen = config.get("IMAGE_SOURCE")
    if chosen not in KEYS:
        chosen = next((name for name, key in KEYS.items() if config.get(key)), "")
    if not spent(chosen):
        return chosen
    others = [n.strip() for n in config.get("IMAGE_FALLBACK", FREE).split(",")]
    return next((n for n in others if n in SOURCES and config.get(KEYS[n]) and not spent(n)), chosen)


def most() -> int:
    """Số tranh mẫu tối đa mỗi cảnh. fal tính tiền cả tranh mẫu nên nhiều hơn thì đắt hơn."""
    try:
        return min(4, max(0, int(config.get("REFERENCES", "3"))))
    except ValueError:
        return 3


def cost(data: dict) -> dict:
    """Số tranh còn phải vẽ và tiền ước tính (chỉ fal có bảng giá rõ: FLUX.2 tính 0,011 USD mỗi megapixel kể cả tranh mẫu, FLUX 3 Klein 0,011 USD mỗi tranh)."""
    left = [] if data.get("manga") else [s for s in data["scenes"] if undrawn(s)]
    usd = None
    if source() == "fal" and config.get("FAL_MODEL", FAL) == FAL:
        usd = round(sum(0.011 * (1.33 + len(references(data, s)[0])) for s in left), 2)
    elif source() == "fal" and "flux-3/klein" in config.get("FAL_MODEL"):
        usd = round(0.011 * len(left), 2)
    elif source() in ("kaggle", "local"):
        usd = 0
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
        if box := (picture.get("boxes") or {}).get(name):  # tranh nhiều người: chỉ gửi phần có người này
            chosen.append({**picture, "box": box})
            notes.append(f"shows the character {name}")
        elif picture in chosen:  # hai người cùng một tranh
            notes[chosen.index(picture)] += f" and {name}"
        else:
            chosen.append(picture)
            others = "" if len(picture["who"]) < 2 else f" (the picture also shows other people; {name} looks like: {people[name].get('look', '')[:160]})"
            notes.append(f"shows the character {name}{others}")
    if len(scene["people"]) == 1 and len(chosen) == 1 and most() > 1:  # một người thì đủ chỗ gửi thêm tranh gốc, giữ nét mặt tốt hơn
        name = scene["people"][0]
        origin = art.get(people.get(name, {}).get("origin"))
        if origin and origin["id"] != chosen[0]["id"]:
            box = (origin.get("boxes") or {}).get(name)
            chosen.append({**origin, "box": box} if box else origin)
            notes.append(f"shows the character {name} in the original art")
    if not chosen and most():
        plain = [a for a in data["art"] if not a.get("text")]
        if plain:
            chosen, notes = [plain[0]], ["shows only the art style to imitate; do not copy its characters"]
    return chosen, notes


STYLE = "polished Japanese light novel illustration, clean line art, soft cel shading, expressive anime characters, cinematic lighting"


def _shown(name: str, notes: list[str]) -> bool:
    """Nhân vật này có tranh mẫu gửi kèm không."""
    return any(re.search(rf"(?:character|and) {re.escape(name)}(?!\w)", n) for n in notes)


def _known(look: str) -> str:
    """Bỏ các chi tiết AI tự đoán từ chữ truyện: đã có tranh mẫu thì để tranh quyết định, kẻo lời đoán lấn át tranh gốc."""
    base, mark, now = look.partition(". At this point")
    return ", ".join(part.strip() for part in re.split(r"[,;]", base) if part.strip() and "assumed" not in part.lower()) + mark + now


def describe(data: dict, scene: dict, notes: list[str]) -> str:
    people = {p["name"]: p for p in data["people"]}
    place = next((p for p in data["places"] if p["name"] == scene["place"]), None)
    lines = [f"Reference image {n} {note}." for n, note in enumerate(notes, 1)]
    if notes:
        lines.append("Keep each character's face, hairstyle, hair color, eye color, outfit and any hat or accessories identical to their reference, but draw a new pose, expression and composition for this scene.")
    lines.append(f"Scene: {scene['image']}")
    if cast := scene["people"]:
        count = ("one", "two", "three", "four")[min(len(cast), 4) - 1]
        lines.insert(0, f"Exactly {count} main character{'s' * (len(cast) > 1)} in the picture, each seen once: {', '.join(cast)}." + (" Each wears only their own hair, hat and clothes." if len(cast) > 1 else ""))
    chapter = scene.get("at") or scene["chapter"]
    for name in scene["people"]:
        text = look_at(people.get(name, {}), chapter)
        if _shown(name, notes):
            text = _known(text)
            if drawn := people[name].get("drawn"):
                text = f"{text}. As drawn in the original art: {drawn}" if "At this point" not in text else text
        if text:
            lines.append(f"{name}: {text}")
            if "At this point" in text and notes:
                lines.append(f"For {name}, the current description overrides the outfit and condition shown in the reference.")
    if place and place.get("look"):
        lines.append(f"Location, {place['name']}: {place['look']}")
    lines.append(f"Art style: {data['style'] or STYLE}.")
    if scene.get("fix"):
        lines.append(f"Important: {scene['fix']}")
    lines.append("A single full-frame illustration whose background scenery fills the whole canvas edge to edge, clean artwork free of any lettering.")
    return "\n".join(lines)


def checked(data: bytes) -> bytes:
    """Đổi về JPEG; ảnh hỏng hoặc đen thui (bị chặn) thì báo lỗi."""
    try:
        picture = Image.open(io.BytesIO(data)).convert("RGB")
    except (OSError, ValueError):
        raise RuntimeError("Ảnh nhận về bị hỏng") from None
    if max(high for _, high in picture.getextrema()) < 12:
        raise Blocked("Nguồn vẽ tranh trả về ảnh đen, có thể cảnh bị chặn. Hãy tả nhẹ hơn")
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=94)
    return out.getvalue()


def sample(key: str, art: dict, size: int = 1024) -> bytes:
    """Tranh mẫu thu nhỏ; tranh nhiều người thì cắt lấy một người, chừa chút lề."""
    data = (project.folder(key) / "art" / art["file"]).read_bytes()
    if box := art.get("box"):
        with Image.open(io.BytesIO(data)) as picture:
            x0, y0, x1, y1 = box
            dx, dy = (x1 - x0) * 0.05, (y1 - y0) * 0.05
            w, h = picture.size
            part = picture.convert("RGB").crop((round(max(0, x0 - dx) * w), round(max(0, y0 - dy) * h), round(min(1, x1 + dx) * w), round(min(1, y1 + dy) * h)))
            if min(part.size) < 512:  # người nhỏ trong tranh lớn: phóng lên cho model nhìn rõ
                scale = 512 / min(part.size)
                part = part.resize((round(part.width * scale), round(part.height * scale)), Image.LANCZOS)
            out = io.BytesIO()
            part.save(out, "JPEG", quality=95)
            data = out.getvalue()
    return small(data, size)


def paint(key: str, prompt: str, art: list[dict], tall: bool | None = None) -> bytes:
    name = source()
    if not name:
        raise NotReady("Chưa có nguồn vẽ tranh. Vào Cài đặt để dán khóa, hoặc tự đưa ảnh vào từng cảnh")
    data = project.load(key)
    refs = [sample(key, a) for a in art]
    try:
        return checked(SOURCES[name](prompt, refs, data["shape"] == "tall" if tall is None else tall))
    except NotReady:
        SPENT[name] = time.strftime("%Y-%m-%d", time.gmtime())
        if spent(source()):
            raise
        log.warning("Nguồn vẽ %s không dùng được, chuyển sang %s", name, source())
        return paint(key, prompt, art, tall)


def undrawn(scene: dict) -> bool:
    """Cảnh còn phải vẽ, kể cả cảnh đang mượn tạm tranh gốc."""
    return not scene["picture"] and (not scene["original"] or bool(scene.get("borrowed")))


def borrow(key: str, why: str) -> int:
    """Hết lượt vẽ: mượn tranh gốc cho các cảnh còn thiếu để vẫn ra được video. Trả về số cảnh phải vẽ lại sau."""
    data = project.load(key)
    left = [s["id"] for s in data["scenes"] if not s["picture"] and not s["original"]]
    if left:
        reuse(key, left)

    def change(p):
        for s in p["scenes"]:
            if s["id"] in left:
                s.update(borrowed=True, error=f"Đang tạm dùng tranh gốc vì chưa vẽ được: {why}"[:300])

    project.edit(key, change)
    return sum(bool(s.get("borrowed")) for s in project.load(key)["scenes"])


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
        scene.pop("borrowed", None)

    project.edit(key, change)
    if old[0]:
        (base / old[0]).unlink(missing_ok=True)


def unseen(data: dict) -> list[tuple[dict, str, list[dict]]]:
    """[(nhân vật, lời nhắc, tranh gửi kèm)] cho người xuất hiện nhiều lần mà chưa có tranh mẫu toàn thân: vẽ trước rồi dùng làm mẫu cho mọi cảnh.
    Người có tranh gốc thì vẽ lại theo tranh gốc, người chưa có thì vẽ theo lời tả."""
    waiting = [s for s in data["scenes"] if undrawn(s)]
    style = next((a for a in data["art"] if not a.get("text") and not a.get("made")), None)
    out = []
    for person in data["people"]:
        if person.get("sheet") or sum(person["name"] in s["people"] for s in waiting) < 2 or not most():
            continue
        if person.get("art"):
            if config.get("CHARACTER_SHEETS", "1") != "0":
                out.append(sheet(data, person))
            continue
        out.append((person, "\n".join([*(["Reference image 1 shows only the art style to imitate; do not copy its characters."] if style else []),
                                       f"Character reference illustration of one person, {person['name']}: {person.get('look') or person.get('role', '')}",
                                       POSE,
                                       f"Art style: {data['style'] or STYLE}.", "No text, no letters, no watermark, only one person."]), [style] if style else []))
    return out


POSE = "Full body from head to shoes, standing, facing the viewer, neutral expression, empty hands, holding nothing, plain light background, the whole outfit clearly visible, filling the height of the picture."


def sheet(data: dict, person: dict) -> tuple[dict, str, list[dict]]:
    """Tranh mẫu toàn thân vẽ theo tối đa ba tranh gốc của nhân vật."""
    name, art = person["name"], {a["id"]: a for a in data["art"]}
    mine = [art[n] for n in dict.fromkeys((person["art"], person.get("dressed"))) if n in art]
    mine += [a for a in data["art"] if name in a["who"] and a not in mine and not a.get("made") and not a.get("text") and (a.get("solo") or name in (a.get("boxes") or {}))]
    refs = [{**a, "box": box} if (box := (a.get("boxes") or {}).get(name)) else a for a in mine[:min(3, most())]]
    return person, "\n".join([*(f"Reference image {n} shows the character {name} in the original art." for n in range(1, len(refs) + 1)),
                              f"Character reference illustration of exactly one character, {name}, the same character as in the references: same face, hair, hat, clothes, colors and proportions. Leave out everyone and everything else.",
                              f"{name}: {_known(person.get('look') or '')}" + (f". As drawn in the original art: {person['drawn']}" if person.get("drawn") else ""), POSE,
                              f"Art style: {data['style'] or STYLE}.", "No text, no letters, no watermark, no signature, only one character, one view."]), refs


def keep_portrait(key: str, name: str, picture: bytes) -> None:
    record = project.add_art(key, picture, name)

    def change(p):
        next(a for a in p["art"] if a["id"] == record["id"]).update(who=[name], made=True, seen=True, solo=True, about=f"Chân dung mẫu của {name}")
        for q in p["people"]:
            if q["name"] == name:
                q.update(origin=q.get("art") or q.get("origin"), art=record["id"], sheet=True)

    project.edit(key, change)


def portraits(key: str) -> None:
    refused = []

    def one(work: tuple) -> None:
        person, prompt, refs = work
        if refused:
            return
        log.info("Đang vẽ chân dung mẫu: %s", person["name"])
        try:
            keep_portrait(key, person["name"], paint(key, prompt, refs, tall=True))  # khổ dọc để người đứng to, rõ
        except NotReady as error:
            refused.append(error)
        except RuntimeError as error:
            log.warning("Chưa vẽ được chân dung %s: %s", person["name"], error)

    stop.each(one, unseen(project.load(key)), 3)
    if refused:
        raise refused[0]


def cast(key: str) -> int:
    """Chỉ vẽ tranh mẫu nhân vật, để người dùng xem và duyệt trước khi vẽ các cảnh."""
    if not source():
        raise NotReady("Chưa có nguồn vẽ tranh. Vào Cài đặt để dán khóa")
    if source() == "kaggle":
        batch(key, None, cast_only=True)
    else:
        portraits(key)
    return len(unseen(project.load(key)))


CHECKING = """Bạn kiểm tra tranh minh họa vừa vẽ cho video kể truyện, trước khi đăng. Các tranh theo đúng thứ tự được đánh số, kèm nội dung cần vẽ và ngoại hình nhân vật.
Trả về JSON: {"bad": [{"n": số tranh, "why": "lỗi gì, tiếng Việt, một câu ngắn", "fix": "chỉ dẫn vẽ lại bằng tiếng Anh, tả điều PHẢI có, một câu"}]}; tranh ổn thì không ghi, không có lỗi thì để [].
Với từng tranh, hãy đếm số nhân vật thấy rõ rồi so với danh sách, và so từng người với ảnh mẫu của họ nếu có (ảnh mẫu nằm sau các tranh, không phải tranh cần kiểm tra).
Chỉ báo lỗi người xem sẽ thấy ngay: có người lạ đứng cạnh nhân vật chính mà nội dung không nhắc, thiếu nhân vật chính, một nhân vật xuất hiện hai lần, hai nhân vật bị vẽ giống hệt nhau, người chỉ còn bóng đen hoặc thiếu đầu, thừa tay chân, mặt méo,
sai hẳn con vật hoặc giới tính, có chữ hay vết gấp giữa tranh, sai hẳn trang phục hoặc kiểu tóc so với ảnh mẫu, nền để trắng trống, bị chia thành nhiều khung, tranh trái hẳn nội dung. Khác biệt nhỏ về màu, góc nhìn, đồ vật, biểu cảm thì bỏ qua.
Nhân vật không có ảnh mẫu thì so với ngoại hình ghi kèm: vẽ sai chất liệu cơ thể (người bằng thiếc mà thành người gỗ), sai loài, giới tính, lứa tuổi hoặc thiếu hẳn đặc điểm nhận dạng chính là lỗi, và "fix" phải tả lại đặc điểm đúng đó."""


def review(key: str, numbers: list[int]) -> dict[int, dict]:
    """{cảnh: {why, fix}} những tranh AI thấy hỏng. AI không xem được ảnh thì coi như không có lỗi."""
    data = project.load(key)
    people, found = {p["name"]: p for p in data["people"]}, {}
    scenes = [s for s in data["scenes"] if s["id"] in numbers and s["picture"]]

    def look(batch: list[dict]) -> None:
        listing = "\n".join(f"Tranh {n}: {s['image']}\n" + "".join(f"  {name}: {(look_at(people.get(name, {}), s.get('at') or s['chapter']))[:400]}{'' if people.get(name, {}).get('art') else ' (không có ảnh mẫu)'}\n" for name in s["people"]) for n, s in enumerate(batch, 1))
        art = {a["id"]: a for a in data["art"]}
        known = [(name, art[people[name]["art"]]) for name in dict.fromkeys(n for s in batch for n in s["people"]) if people.get(name, {}).get("art") in art][:6]
        listing += "".join(f"\nẢnh {len(batch) + n} là ảnh mẫu của {name}" for n, (name, _) in enumerate(known, 1))
        try:
            models = [sample(key, {**a, "box": box} if (box := (a.get("boxes") or {}).get(name)) else a, 512) for name, a in known]
            reply = ask(CHECKING, listing, lambda d: isinstance(d["bad"], list) or d["bad"]["x"], [small((project.folder(key) / "pictures" / s["picture"]).read_bytes(), 768) for s in batch] + models)
        except (RuntimeError, OSError) as error:
            log.warning("AI chưa kiểm tra được tranh: %s", error)
            return
        for bad in reply["bad"]:
            if isinstance(bad, dict) and str(bad.get("n", "")).isdigit() and 1 <= int(bad["n"]) <= len(batch):
                found[batch[int(bad["n"]) - 1]["id"]] = {k: " ".join(str(bad.get(k) or "").split())[:500] for k in ("why", "fix")}

    log.info("AI đang kiểm tra %s tranh", len(scenes))
    stop.each(look, [scenes[n:n + 6] for n in range(0, len(scenes), 6)], 3)
    return found


AIMING = """Bạn chọn góc máy cho video ghép từ tranh. Các tranh theo đúng thứ tự được đánh số.
Trả về JSON: {"pictures": [{"n": số tranh, "faces": [trái, trên, phải, dưới], "cover": 0-10}]} với đủ mọi tranh.
faces: khung nhỏ nhất chứa trọn ĐẦU các nhân vật chính, tính theo phần trăm chiều rộng và chiều cao tranh (0-100). Không có nhân vật thì khung chứa điểm đáng nhìn nhất.
cover: tranh hợp làm ảnh bìa tới đâu: có nhân vật rõ mặt, cảm xúc hoặc kịch tính, nền đầy đủ, nhìn nhỏ vẫn hiểu, không lộ kết truyện."""


def aim(key: str) -> None:
    """Hỏi AI mặt nhân vật nằm đâu và tranh nào hợp làm bìa. Mỗi tranh chỉ hỏi một lần; AI lỗi thì dựng theo cách đoán."""
    if config.get("PICTURE_CHECK", "1") == "0" or project.load(key).get("manga"):
        return
    waiting: dict[str, Path] = {}
    for scene in project.load(key)["scenes"]:
        path = project.picture_of(key, scene)
        if path and (scene.get("aim") or {}).get("of") != path.name:
            waiting[path.name] = path
    if not waiting:
        return
    log.info("AI đang chọn góc máy cho %s tranh", len(waiting))
    found: dict[str, dict] = {}

    def see(batch: list[Path]) -> None:
        try:
            reply = ask(AIMING, f"Có {len(batch)} tranh.", lambda d: [[float(v) for v in p["faces"]][3] for p in d["pictures"]], [small(p.read_bytes(), 768) for p in batch])
        except (RuntimeError, OSError) as error:
            log.warning("AI chưa chọn được góc máy: %s", error)
            return
        for item in reply["pictures"]:
            if str(item.get("n", "")).isdigit() and 1 <= int(item["n"]) <= len(batch):
                box = [min(1.0, max(0.0, float(v) / 100)) for v in item["faces"][:4]]
                if box[0] < box[2] and box[1] < box[3]:
                    cover = item.get("cover")
                    found[batch[int(item["n"]) - 1].name] = {"faces": box, "cover": cover if isinstance(cover, (int, float)) else 0}

    paths = list(waiting.values())
    stop.each(see, [paths[n:n + 6] for n in range(0, len(paths), 6)], 3)

    def keep(data: dict) -> None:
        for scene in data["scenes"]:
            path = project.picture_of(key, scene)
            if path and path.name in found:
                scene["aim"] = {"of": path.name, **found[path.name]}

    project.edit(key, keep)


def polish(key: str, numbers: list[int]) -> None:
    """Soi tranh vừa vẽ, vẽ lại tối đa hai lần cảnh hỏng, cảnh nào vẫn hỏng thì ghi chú để người dùng xem."""
    if config.get("PICTURE_CHECK", "1") == "0" or not numbers:
        return
    bad = review(key, numbers)
    for _ in range(2):
        if not bad or source() == "kaggle":  # Kaggle mỗi lần mở máy mất nhiều phút nên chỉ ghi chú
            break
        log.info("Vẽ lại %s tranh chưa đạt", len(bad))
        project.edit(key, lambda p: [s.update(fix=bad[s["id"]]["fix"]) for s in p["scenes"] if s["id"] in bad])
        try:
            draw(key, list(bad))
            bad = review(key, list(bad))
        except (NotReady, RuntimeError) as error:
            log.warning("Chưa vẽ lại được: %s", error)
            break
    project.edit(key, lambda p: [s.update(error=f"Tranh có thể chưa đạt: {bad[s['id']]['why']}") for s in p["scenes"] if s["id"] in bad and s["picture"]])


def failed_scene(key: str, number: int, why: str) -> None:
    project.edit(key, lambda p: [s.update(error=why[:300]) for s in p["scenes"] if s["id"] == number])


def plan(key: str, only: list[int] | None, cast_only: bool = False) -> tuple[list[dict], dict[str, bytes], dict[str, str]]:
    """Một lô cho máy GPU ở xa: (việc cần vẽ, tranh mẫu, {số: tên} của các chân dung phải vẽ trước)."""
    data = project.load(key)
    size = {"width": 864, "height": 1536} if data["shape"] == "tall" else {"width": 1536, "height": 864}
    items, files, people = [], {}, {}

    def refs(art: list[dict]) -> list[str]:
        names = []
        for a in art:
            if a.get("later"):
                names.append(a["file"])
                continue
            name = f"r{a['id']}{'-' + '-'.join(str(round(v * 100)) for v in a['box']) if a.get('box') else ''}.jpg"
            files.setdefault(name, sample(key, a, 896))
            names.append(name)
        return names

    for n, (person, prompt, style) in enumerate(unseen(data) if only is None else [], 1):
        items.append({"name": f"p{n}.jpg", "prompt": prompt, "refs": refs(style), "width": 896, "height": 1152})
        people[str(n)] = person["name"]
        data["art"].append({"id": -n, "file": f"p{n}.jpg", "who": [person["name"]], "later": True, "about": "", "solo": True})
        person.update(origin=person.get("art"), art=-n)
    for s in [] if cast_only else data["scenes"]:
        if s["id"] in only if only is not None else undrawn(s):
            art, notes = references(data, s)
            items.append({"name": f"s{s['id']}.jpg", "prompt": describe(data, s, notes), "refs": refs(art), **size})
    return items, files, people


def receive(key: str, name: str, picture: bytes | None, why: str, people: dict[str, str]) -> bool:
    """Nhận một tranh của lô: s12.jpg là cảnh 12, p1.jpg là chân dung mẫu số 1."""
    kind, number = name[0], int(name[1:-4])
    try:
        if picture is None:
            raise RuntimeError(why)
        picture = checked(picture)
        if kind == "s":
            keep(key, number, picture)
        else:
            keep_portrait(key, people[str(number)], picture)
        return True
    except (RuntimeError, ValueError) as error:
        if kind == "s":
            failed_scene(key, number, str(error))
        return False


def batch(key: str, only: list[int] | None, cast_only: bool = False) -> int:
    """Kaggle: gửi mọi tranh trong một lô, cả chân dung mẫu, vì mỗi lần mở máy GPU mất nhiều phút."""
    came = {}

    def arrived(name: str, picture: bytes | None, why: str) -> None:
        came[name] = receive(key, name, picture, why, project.load(key)["kaggle"]["people"])

    try:
        if remote.collect(key, arrived) and only is not None:
            only = [n for n in only if f"s{n}.jpg" not in came]  # vừa lấy về rồi
        items, files, people = plan(key, only, cast_only)
        if items:
            remote.run(key, items, files, people, arrived)
    except remote.Refused as error:
        raise NotReady(str(error)) from None
    return list(came.values()).count(False)


def draw(key: str, only: list[int] | None = None) -> int:
    """Vẽ các cảnh chưa có tranh, hoặc vẽ lại những cảnh được chọn. Trả về số cảnh lỗi."""
    if not source():
        raise NotReady("Chưa có nguồn vẽ tranh. Vào Cài đặt để dán khóa, hoặc tự đưa ảnh vào từng cảnh")
    if source() == "kaggle":
        before = {s["id"]: s["picture"] for s in project.load(key)["scenes"]}
        try:
            failed = batch(key, only)
        except NotReady:
            SPENT["kaggle"] = time.strftime("%Y-%m-%d", time.gmtime())
            if spent(source()):
                raise
            log.warning("Kaggle không dùng được, chuyển sang %s", source())
            return draw(key, only)
        if only is None:
            polish(key, [s["id"] for s in project.load(key)["scenes"] if s["picture"] and s["picture"] != before.get(s["id"])])
        return failed
    if only is None:
        portraits(key)
    data = project.load(key)
    todo = [s for s in data["scenes"] if (s["id"] in only if only is not None else undrawn(s))]
    done, failed, refused, blocked = [], [], [], []

    def one(scene: dict) -> None:
        if refused or len(failed) >= 5 and not done:  # hỏng hết thì dừng, khỏi tốn tiền
            return
        art, notes = references(data, scene)
        try:
            try:
                picture = paint(key, describe(data, scene, notes), art)
            except Blocked:  # bộ lọc hay chặn nhầm: nhờ AI tả lại cho nhẹ rồi thử thêm một lần
                log.info("Cảnh %s bị từ chối, đang tả lại nhẹ hơn", scene["id"])
                gentle = soften(key, scene["id"])
                picture = paint(key, describe(data, {**scene, "image": gentle}, notes), art)
                project.edit(key, lambda p: [s.update(image=gentle) for s in p["scenes"] if s["id"] == scene["id"]])
            keep(key, scene["id"], picture)
            done.append(scene["id"])
        except NotReady as error:
            refused.append(error)
            return
        except Exception as error:  # một cảnh lỗi không được làm hỏng cả lượt
            text = str(error) if isinstance(error, (RuntimeError, ValueError)) else type(error).__name__
            failed.append(text)
            if isinstance(error, Blocked):
                blocked.append(scene["id"])
            failed_scene(key, scene["id"], text)
        log.info("Đang vẽ tranh %s/%s", len(done) + len(failed), len(todo))

    log.info("Đang vẽ tranh 0/%s", len(todo))
    stop.each(one, todo, 3)
    if refused:
        raise refused[0]
    if failed and not done:
        raise RuntimeError(f"Không vẽ được tranh nào. {failed[-1]}")
    if only is None:
        polish(key, done)
        if blocked and any(not a.get("text") for a in data["art"]):  # hơn là giữ tranh của cảnh trước, thường sai người
            reuse(key, blocked)
            for number in blocked:
                failed_scene(key, number, "Nguồn vẽ tranh chặn cảnh này nên tạm dùng tranh gốc. Muốn vẽ thì tả nhẹ hơn rồi vẽ lại")
    return len(failed)
