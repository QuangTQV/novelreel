"""Một dự án video = một thư mục trong data/projects: project.json, truyện, tranh gốc, tranh vẽ, giọng đọc, video."""

import copy
import json
import os
import re
import secrets
import shutil
import threading
import time
from pathlib import Path

from . import book, config

MODES = {"full": "Đầy đủ (đọc nguyên văn)", "deep": "Review kĩ", "quick": "Review nhanh"}
RIGHTS = {"own": "Truyện của tôi", "allowed": "Được tác giả cho phép", "free": "Hết bản quyền hoặc giấy phép mở", "none": "Chưa có phép, chỉ xem riêng"}
SIZES = {"wide": (1920, 1080), "tall": (1080, 1920)}
VOLUME = 450_000  # số ký tự của khoảng một tập light novel
LOCK = threading.RLock()


def home() -> Path:
    path = config.data_dir() / "projects"
    path.mkdir(exist_ok=True)
    return path


def folder(key: str) -> Path:
    if not re.fullmatch(r"[a-z0-9-]{6,60}", key) or not (home() / key / "project.json").exists():
        raise ValueError("Không có dự án này")
    return home() / key


def load(key: str) -> dict:
    with LOCK:
        return json.loads((folder(key) / "project.json").read_text(encoding="utf-8"))


def _write(key: str, data: dict) -> None:
    path = home() / key / "project.json"
    partial = path.with_suffix(".part")
    partial.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    for wait in (0.05, 0.1, 0.2, 0.4, 0.8, 0):
        try:
            partial.replace(path)
            return
        except PermissionError:  # Windows: chương trình khác đang mở file
            if not wait:
                raise
            time.sleep(wait)


def edit(key: str, change) -> dict:
    """Đọc, sửa, ghi trong một lượt để trang web và việc chạy nền không ghi đè nhau."""
    with LOCK:
        data = load(key)
        change(data)
        _write(key, data)
        return data


def every() -> list[dict]:
    out = []
    for path in home().glob("*/project.json"):
        try:
            with LOCK:
                data = json.loads(path.read_text(encoding="utf-8"))
            out.append({"key": path.parent.name, **{k: data.get(k) for k in ("title", "mode", "created", "part", "scripted")},
                        "scenes": len(data.get("scenes", [])), "video": (path.parent / "video.mp4").exists()})
        except (OSError, ValueError):
            continue
    return sorted(out, key=lambda p: p["created"] or 0, reverse=True)


def default_last(chapters: list[dict], first: int, mode: str) -> int:
    """Đọc nguyên văn thì chỉ một chương; review thì tới khoảng một tập, để không vô tình xử lý cả nghìn chương."""
    if mode == "full":
        return first
    size = 0
    for n in range(first, len(chapters) + 1):
        size += len(chapters[n - 1]["text"])
        if size > VOLUME:
            return max(first, n - 1)
    return len(chapters)


def create(source: Path, title: str = "", mode: str = "quick", shape: str = "wide", language: str = "tiếng Việt", translate: bool = False,
           minutes: float = 0, first: int = 1, last: int = 0, notes: str = "", voice: str = "", spoil: str = "all", opinion: str = "", rights: str = "", manga: bool = False, direction: str = "rtl", after: str = "") -> str:
    if mode not in MODES or shape not in SIZES:
        raise ValueError("Chế độ hoặc khổ video không đúng")
    from . import comic, film

    earlier = finished(after) if after else None
    movie = film.is_film(source)
    if movie and mode not in film.MODES:
        raise ValueError("Phim chỉ có review kĩ và review nhanh, không chiếu lại trọn phim")
    manga = manga or movie or comic.is_comic(source)
    key = time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3)
    base = home() / key
    try:
        about = film.bring(source, base) if movie else None
        chapters, art, named = ([{"title": " ".join((title or source.stem).split())[:120], "text": "", "pages": []}], [], "") if movie else (comic.unpack(source, base / "pages"), [], "") if manga else book.read(source)
        first = max(1, int(first or 1))
        last = min(int(last or 0) or (comic.default_last if manga else default_last)(chapters, first, mode), len(chapters))
        if first > last:
            raise ValueError(f"Truyện có {len(chapters)} chương, hãy chọn lại chương")
    except BaseException:
        shutil.rmtree(base, ignore_errors=True)
        raise
    name = " ".join((title or named or source.stem).split())[:120]
    (base / "art").mkdir(parents=True, exist_ok=True)
    (base / "pictures").mkdir()
    (base / "voice").mkdir()
    (base / "book.json").write_text(json.dumps(chapters, ensure_ascii=False), encoding="utf-8")
    _write(key, {"title": name, "mode": mode, "shape": shape, "language": " ".join(language.split())[:40] or "tiếng Việt", "translate": bool(translate),
                 "minutes": max(0, min(180, float(minutes or 0))), "first": first, "last": last, "notes": notes.strip()[:4000], "voice": voice.strip()[:80],
                 "spoil": spoil if spoil in ("all", "hint", "none") else "all", "opinion": opinion.strip()[:3000], "rights": rights if rights in RIGHTS else "",
                 "created": time.time(), "chapters": [c["title"] for c in chapters], "art": [], "people": [], "places": [], "style": "",
                 "summaries": {}, "events": [], "scenes": [],
                 **({"manga": True, "direction": direction if direction in ("rtl", "ltr", "down") else "rtl", "panels": []} if manga else {}),
                 **({"film": about, "direction": "ltr"} if movie else {})})
    if earlier:
        edit(key, lambda p: inherit(p, after, earlier, False, key))
    for picture in art:
        add_art(key, picture)
    return key


def finished(key: str) -> dict:
    data = load(key)
    if not data.get("scripted"):
        raise ValueError(f"Video trước ({data['title']}) chưa viết xong kịch bản, nên chưa có gì để kể tiếp")
    return data


def inherit(p: dict, key: str, old: dict, same_book: bool, new: str) -> None:
    """Đưa những gì video trước đã biết sang video sau: nhân vật, xưng hô, nơi chốn, tranh mẫu, nét vẽ, giọng và mạch chuyện."""
    keep = copy.deepcopy({k: old[k] for k in ("people", "places", "pairs", "art", "style", "says") if old.get(k)})
    if not same_book:  # sách khác đánh số chương lại từ đầu: chỉ giữ tình trạng mới nhất, coi như có từ trước chương 1
        for person in keep.get("people", []):
            person["states"] = [{**s, "from": 0} for s in person.get("states", [])[-1:]]
        latest = {(k["from"], k["to"]): {**k, "since": 0} for k in sorted(keep.get("pairs", []), key=lambda k: k["since"])}
        keep["pairs"] = list(latest.values())
    p.update(keep, voice=p["voice"] or old["voice"], part=old.get("part", 1) + 1, after={"key": key, "last": old["last"] if same_book else 0},
             earlier=[t for t in (old.get("before", ""), *(old["summaries"][str(n)] for n in range(len(old["summaries"])))) if t],
             told=" ".join([old.get("told", ""), *(s["voice"] for s in old["scenes"])]).strip()[-6000:])
    for art in p["art"]:
        shutil.copyfile(home() / key / "art" / art["file"], home() / new / "art" / art["file"])


def follow(key: str) -> str:
    """Dự án cho các chương kế tiếp trong cùng file truyện, không phải đưa file vào lại."""
    old = finished(key)
    book_ = json.loads((folder(key) / "book.json").read_text(encoding="utf-8"))
    first = old["last"] + 1
    if first > len(book_):
        if old.get("film"):
            raise ValueError("Tập sau nằm ở file khác: hãy tạo dự án ở trang chủ và chọn “Tiếp theo của”")
        raise ValueError("Đã hết chương trong file này. Có file mới thì tạo dự án ở trang chủ và chọn “Tiếp theo của”")
    new = time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3)
    base = home() / new
    try:
        for name in ("art", "pictures", "voice", *(["pages"] if old.get("manga") else [])):
            (base / name).mkdir(parents=True)
        shutil.copyfile(folder(key) / "book.json", base / "book.json")
        for page in (page for c in book_ for page in c.get("pages", [])):
            try:
                os.link(folder(key) / "pages" / page, base / "pages" / page)  # không tốn thêm chỗ
            except OSError:
                shutil.copyfile(folder(key) / "pages" / page, base / "pages" / page)
        last = min(len(book_), old["last"] + old["last"] - old["first"] + 1)
        data = {k: copy.deepcopy(old[k]) for k in ("title", "mode", "shape", "language", "translate", "minutes", "notes", "voice", "spoil", "rights", "chapters", "manga", "direction", "limit") if k in old}
        data.update(first=first, last=last, opinion="", created=time.time(), art=[], people=[], places=[], style="", summaries={}, events=[], scenes=[], **({"panels": []} if old.get("manga") else {}))
        inherit(data, key, old, True, new)
        _write(new, data)
    except BaseException:
        shutil.rmtree(base, ignore_errors=True)
        raise
    return new


def past(data: dict) -> str:
    """Chuyện ở các video trước. Chọn lại chương sớm hơn chỗ đã kể thì không dùng, để khỏi lộ trước."""
    last = (data.get("after") or {}).get("last", 0)
    return data.get("before", "") if data["first"] > last else ""


def named(data: dict) -> str:
    part = data.get("part", 1)
    return data["title"] + (f" - Phần {part}" if part > 1 and "vi" in data["language"].lower() else f" - Part {part}" if part > 1 else "")


def add_art(key: str, data: bytes, name: str = "") -> dict:
    picture = book.usable(data)
    if not picture:
        raise ValueError(f"Ảnh {name} hỏng hoặc nhỏ hơn {book.SMALLEST} điểm ảnh".replace("  ", " "))
    record: dict = {}

    def change(p):
        number = 1 + max((a["id"] for a in p["art"]), default=0)
        record.update(id=number, file=f"{number:03d}.jpg", name=Path(name).stem[:80], who=[], about="", seen=False)
        (home() / key / "art" / record["file"]).write_bytes(picture)
        p["art"].append(record)

    edit(key, change)
    return record


def chapters(key: str) -> list[dict]:
    """Các chương được chọn, kèm số thứ tự trong sách."""
    data = load(key)
    everything = json.loads((folder(key) / "book.json").read_text(encoding="utf-8"))
    chosen = [{**c, "number": n} for n, c in enumerate(everything, 1) if data["first"] <= n <= data["last"]]
    if data.get("manga"):  # chữ của truyện tranh là bản ghi từng khung
        from . import comic

        for c in chosen:
            c["text"] = "\n".join(comic.line_of(p) for p in data["panels"] if p["chapter"] == c["number"] and p["see"] and not p["skip"])
    return chosen


def picture_of(key: str, scene: dict) -> Path | None:
    """File ảnh của một cảnh: ảnh đã vẽ, hoặc tranh gốc được chọn."""
    base = home() / key
    if scene.get("panels"):
        from . import comic

        return comic.path_of(key, load(key), scene["panels"][0])
    if scene.get("picture") and (path := base / "pictures" / scene["picture"]).exists():
        return path
    art = next((a for a in load(key)["art"] if a["id"] == scene.get("original")), None)
    return base / "art" / art["file"] if art else None


def remove(key: str) -> None:
    shutil.rmtree(folder(key))
