"""Giao diện trên máy của bạn: tải truyện lên, sửa hồ sơ nhân vật, duyệt từng cảnh, dựng video."""

import base64
import json
import logging
import re
import secrets
import threading
import time
import webbrowser
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit
from urllib.request import urlopen

from . import book, colab, config, film, images, llm, project, publish, remote, render, series, settings, shorts, stop, story, tts, vieneu

log = logging.getLogger("novelreel.web")
TOKEN = secrets.token_urlsafe(16)  # chặn trang web khác gửi lệnh hộ
MAX_UPLOAD = 500 * 1024 ** 2
MAX_FILM = 20 * 1024 ** 3
STATE = {"running": False, "key": "", "message": "", "error": "", "done": ""}
LOCK = threading.Lock()
STATIC = Path(__file__).with_name("static")
KINDS = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".jpg": "image/jpeg", ".mp4": "video/mp4", ".mp3": "audio/mpeg",
         ".srt": "text/plain; charset=utf-8", ".txt": "text/plain; charset=utf-8"}
RESULTS = ("video.mp4", "video.srt", "thumbnail.jpg", "description.txt", *(f"short-{n}.mp4" for n in range(1, shorts.MOST + 1)))


class Progress(logging.Handler):
    def emit(self, record):
        if STATE["running"]:
            STATE["message"] = record.getMessage()


def draw_all(key: str) -> str:
    failed = images.draw(key)
    return f"Còn {failed} cảnh chưa vẽ được, xem lý do ở từng cảnh" if failed else "Đã vẽ xong"


def finish(key: str) -> str:
    """Vẽ hết các cảnh; hết lượt vẽ thì mượn tranh gốc để vẫn ra được video."""
    try:
        return draw_all(key)
    except images.NotReady as error:
        if not project.load(key)["art"]:
            raise
        log.warning("%s. Dùng tạm tranh gốc", error)
        left = images.borrow(key, str(error))
        return f"{left} cảnh đang tạm dùng tranh gốc vì hết lượt vẽ. Khi có lượt lại, bấm Vẽ tranh còn thiếu rồi Dựng video"


def everything(key: str) -> str:
    story.script(key)
    if project.load(key).get("manga"):
        render.render(key)
        return "Video đã xong"
    note = finish(key)
    render.render(key)
    return "Video đã xong" + (f". {note}" if note != "Đã vẽ xong" else "")


def repost(key: str) -> str:
    publish.write(key)
    if (project.folder(key) / "video.mp4").exists():
        render.describe(key)
    return "Đã viết tên video và lời giới thiệu"


STEPS = {
    "post": repost,
    "prepare": lambda key: story.prepare(key) or "Đã đọc xong. Hãy xem lại nhân vật rồi viết kịch bản",
    "script": lambda key: story.script(key) or "Đã có kịch bản. Hãy xem lại các cảnh rồi vẽ tranh",
    "again": lambda key: (story.restart(key), story.script(key)) and "Đã viết lại kịch bản",
    "cast": lambda key: "Còn nhân vật chưa vẽ được tranh mẫu, hãy thử lại" if images.cast(key) else "Đã có tranh mẫu. Hãy xem ở mục Nhân vật rồi vẽ các cảnh",
    "draw": draw_all,
    "reuse": lambda key: story.reuse(key) or "Đã chọn tranh gốc cho các cảnh",
    "render": lambda key: render.render(key) and "Video đã xong",
    "all": everything,
    "shorts": lambda key: f"Đã cắt {shorts.make(key)} video ngắn",
}


def start(key: str, step: str, only: list[int] | None = None) -> None:
    project.load(key)
    if step not in STEPS:
        raise ValueError("Không có bước này")
    if step in ("cast", "draw", "reuse") and project.load(key).get("manga"):
        raise ValueError("Truyện tranh dùng khung có sẵn, không cần vẽ")

    def work():
        if step == "draw" and only:
            failed = images.draw(key, only)
            return f"Có {failed} cảnh chưa vẽ được" if failed else "Đã vẽ lại"
        return STEPS[step](key)

    launch(key, work)


def launch(key: str, job) -> None:
    """Chạy nền một việc; job trả về câu báo xong."""
    with LOCK:
        if STATE["running"]:
            raise Busy("Đang làm một việc khác, chờ xong hoặc bấm Dừng")
        STATE.update(running=True, key=key, message="Đang bắt đầu", error="", done="")

    def work():
        stop.begin()
        try:
            STATE.update(done=job())
        except stop.Stopped:
            STATE.update(done="Đã dừng. Chạy lại sẽ làm tiếp từ chỗ dở")
        except (RuntimeError, ValueError) as error:
            STATE.update(error=str(error))
        except Exception as error:
            log.exception("Việc chạy nền lỗi")
            STATE.update(error=f"Lỗi {type(error).__name__}. Xem chi tiết trong cửa sổ dòng lệnh")
        finally:
            stop.end()
            STATE.update(running=False, message="")

    threading.Thread(target=work, daemon=True).start()


class Busy(RuntimeError):
    pass


def view(key: str) -> dict:
    """Dữ liệu cho trang dự án, kèm ước tính."""
    data = project.load(key)
    chapters = project.chapters(key)
    size = sum(len(c["text"]) for c in chapters)
    parts = len(story.parts(chapters))
    if data["scenes"]:
        minutes = sum(len(s["voice"]) for s in data["scenes"]) / story.rate(data["scenes"][0]["voice"]) / 60
    elif data["mode"] == "full" and data.get("manga"):
        minutes = story.comic.words(data) / 190 if data["panels"] else 0
    elif data["mode"] == "full":
        minutes = size / story.rate(chapters[0]["text"]) / 60
    else:
        minutes = story.target(data, parts)
    left = images.cost(data)
    return {**{k: v for k, v in data.items() if k not in ("summaries", "events", "digest", "kaggle", "colab", "earlier", "told", "lines")}, "more": bool(data.get("scripted")) and data["last"] < len(data["chapters"]), "advice": advice(data), "waiting": bool(data.get("kaggle")), "colab": bool(data.get("colab")), "rightsNames": project.RIGHTS, "read": len(data["summaries"]), "key": key, "modes": film.MODES if data.get("film") else story.comic.MODES if data.get("manga") else project.MODES,
            "pages": sum(len(c.get("pages", [])) for c in chapters),
            "estimate": {"characters": size, "parts": parts, "minutes": round(minutes, 1), "pictures": len(data["scenes"]) or round(minutes * 60 / story.seconds()), **left},
            "files": {name: int((project.folder(key) / name).stat().st_mtime) for name in RESULTS if (project.folder(key) / name).exists()}}


def states(raw) -> list[dict]:
    """Ngoại hình theo chương, từ các dòng dạng `12: wearing a school uniform`."""
    if isinstance(raw, list):
        raw = "\n".join(f"{s.get('from')}: {s.get('look')}" for s in raw if isinstance(s, dict))
    found = {int(n): " ".join(text.split())[:300] for n, text in re.findall(r"^\s*(\d{1,5})\s*:\s*(\S.*)$", str(raw or ""), re.M)}
    return [{"from": n, "look": text} for n, text in sorted(found.items())]


def advice(data: dict) -> list[str]:
    """Nhắc trước khi đăng. Dựa trên chính sách công khai của YouTube, không phải tư vấn pháp lý."""
    out = []
    if data["mode"] == "full" and data.get("rights") != "own":
        out.append("YouTube không cho kiếm tiền từ video chỉ đọc lại tác phẩm người khác, kể cả khi được phép. Muốn kiếm tiền thì nên dùng truyện của bạn, hoặc làm review có nhận xét riêng.")
    if data["mode"] != "full" and not data.get("opinion"):
        out.append("Thêm nhận xét của chính bạn trong Tùy chọn: video tóm tắt thuần túy dễ bị coi là nội dung lặp lại, thiếu góc nhìn riêng.")
    if data.get("rights") in ("", "none"):
        out.append("Bạn chưa xác nhận có quyền dùng truyện này. Đăng công khai cần được tác giả cho phép; tranh gốc cũng có bản quyền riêng.")
    if data.get("film"):
        if data.get("rights") not in ("own", "free"):
            out.append("YouTube, Facebook và TikTok tự quét hình và tiếng của phim. Video có thể bị chặn hoặc mất tiền dù là review, vì hãng phim được quyền yêu cầu. Lời bình của riêng bạn giúp ích khi khiếu nại nhưng không bảo đảm. Nên làm video ngắn, ít câu thoại gốc, ghi tên phim và hãng.")
        if data.get("heard") == "không có":
            out.append("Phim không có lời thoại nào nên AI chỉ dựa vào hình. Có file phụ đề thì đưa vào ở mục Các cảnh quay rồi làm lại.")
        elif data.get("heard") == "máy nghe":
            out.append("Lời thoại do máy nghe nên có thể sai tên riêng. Có file phụ đề .srt thì đưa vào sẽ chính xác hơn.")
        if data["minutes"] and data["minutes"] * 60 > data["film"]["duration"] * 0.5:
            out.append("Video dài hơn nửa phim, gần như chiếu lại phim. Hãy giảm số phút.")
    elif data.get("manga") and data.get("rights") not in ("own", "free"):
        out.append("Video chiếu nhiều khung truyện dễ bị chủ sở hữu khiếu nại bản quyền, kể cả khi là review. Chỉ dùng số khung cần thiết, và ghi tên tác giả, nhà xuất bản trong mô tả.")
    if data["first"] > 1 and not project.past(data) and not data.get("earlier"):
        out.append(f"Video bắt đầu từ chương {data['first']} mà AI chưa biết chuyện trước đó. Nếu đã làm video cho các chương trước thì bấm Làm video tiếp theo ở dự án đó, hoặc tự ghi vào ô Chuyện trước đó trong Tùy chọn.")
    elif (data.get("after") or {}).get("last") and data["first"] > data["after"]["last"] + 1:
        out.append(f"Video trước dừng ở chương {data['after']['last']}, video này bắt đầu từ chương {data['first']}. Các chương ở giữa AI chưa đọc, hãy ghi thêm vào ô Chuyện trước đó.")
    unread = [p["id"] for p in data.get("panels", []) if p.get("unread")]
    if unread:
        out.append(f"AI không đọc được {len(unread)} khung nên không có trong video: {', '.join(map(str, unread[:20]))}{'…' if len(unread) > 20 else ''}. Nếu là khung quan trọng, hãy thêm số khung và sửa lời ở cảnh gần nó.")
    share = commentary(data)
    if share is not None and share < 20:
        out.append(f"Chỉ khoảng {share}% lời đọc là nhận xét, phân tích; còn lại là kể lại truyện. Viết nhiều hơn vào ô Nhận xét của bạn rồi viết lại kịch bản để video có góc nhìn riêng.")
    return out


def commentary(data: dict) -> int | None:
    """Phần trăm lời đọc là nhận xét, theo cách AI tự ghi khi viết kịch bản."""
    marked = [s for s in data["scenes"] if s.get("kind")]
    if data["mode"] == "full" or not marked:
        return None
    return round(100 * sum(len(s["voice"]) for s in marked if s["kind"] == "comment") / max(1, sum(len(s["voice"]) for s in marked)))


def save(key: str, asked: dict) -> int:
    """Người dùng sửa phần chung và hồ sơ nhân vật. Trả về số video cùng bộ được sửa theo."""
    moves: list[tuple[str, str]] = []
    line = lambda value, size=500: " ".join(str(value or "").split())[:size]

    def change(p):
        art = {a["id"] for a in p["art"]}
        if "people" in asked:
            people = []
            for q in asked["people"][:200]:
                name = line(q.get("name"), 80)
                twin = next((x for x in people if name and x["name"].lower() == name.lower()), None)
                if twin:  # đặt trùng tên người khác nghĩa là hai hồ sơ của cùng một người
                    was = line(q.get("was"), 80)
                    twin["aliases"] = [a for a in dict.fromkeys([*twin["aliases"], *([was] if was and was != twin["name"] else []), *(line(a, 80) for a in q.get("aliases") or [] if line(a))]) if a != twin["name"]][:8]
                    for field in ("look", "role", "address", "drawn"):
                        twin[field] = twin[field] or line(q.get(field))
                    if not twin["art"] and q.get("art") in art:
                        twin.update(art=q["art"], sheet=bool(q.get("sheet")))
                    if was and was != twin["name"]:
                        story.rename(p, was, twin["name"])
                        moves.append((was, twin["name"]))
                elif name:
                    people.append({"name": name, "aliases": [line(a, 80) for a in q.get("aliases") or [] if line(a)][:8], "look": line(q.get("look")),
                                   "states": states(q.get("states")), "role": line(q.get("role")), "address": line(q.get("address")), "art": q.get("art") if q.get("art") in art else None,
                                   "drawn": line(q.get("drawn")), "dressed": q.get("dressed") if q.get("dressed") in art else None,
                                   "origin": q.get("origin") if q.get("origin") in art else None, "sheet": bool(q.get("sheet"))})
                    was = line(q.get("was"), 80)
                    if was and was != name:  # đổi tên thì các cảnh và tranh đổi theo
                        story.rename(p, was, name, everywhere=True)
                        moves.append((was, name))
            p["people"] = people
        if "pairs" in asked:
            p["pairs"] = story.pairs_from(asked["pairs"], p["people"])
        if "limit" in asked and p.get("manga"):
            p["limit"] = max(0, min(500, int(asked["limit"] or 0)))
        if "places" in asked:
            p["places"] = [{"name": line(q.get("name"), 80), "look": line(q.get("look"))} for q in asked["places"][:200] if line(q.get("name"))]
        for field, size in (("style", 400), ("voice", 80), ("title", 120), ("language", 40)):
            if field in asked:
                p[field] = line(asked[field], size) or p[field] * (field in ("title", "language"))
        if "says" in asked:
            p["says"] = str(asked["says"]).strip()[:5000]
        if "opinion" in asked:
            p["opinion"] = str(asked["opinion"]).strip()[:3000]
        for field, allowed in (("spoil", story.SPOIL), ("rights", project.RIGHTS)):
            if asked.get(field) in allowed:
                p[field] = asked[field]
        if "before" in asked:
            p["before"] = str(asked["before"]).strip()[:8000]
        if "notes" in asked:
            p["notes"] = str(asked["notes"]).strip()[:4000]
        if "minutes" in asked:
            p["minutes"] = max(0.0, min(180.0, float(asked["minutes"] or 0)))
        if "translate" in asked:
            p["translate"] = bool(asked["translate"])
        if p.get("manga") and not p.get("film") and asked.get("direction") in ("rtl", "ltr", "down") and asked["direction"] != p["direction"]:
            p.update(direction=asked["direction"], panels=[], summaries={}, events=[], digest={}, missed=[], scenes=[], cut=0, scripted=False)
        if asked.get("shape") in project.SIZES:
            p["shape"] = asked["shape"]
        if asked.get("mode") in (film.MODES if p.get("film") else project.MODES) and asked["mode"] != p["mode"]:
            p.update(mode=asked["mode"], scenes=[], cut=0, scripted=False, missed=[])
        if "first" in asked or "last" in asked:
            first, last = int(asked.get("first") or p["first"]), int(asked.get("last") or p["last"])
            if not 1 <= first <= last <= len(p["chapters"]):
                raise ValueError(f"Chương phải từ 1 đến {len(p['chapters'])}")
            if (first, last) != (p["first"], p["last"]):
                p.update(first=first, last=last, summaries={}, events=[], digest={}, missed=[], scenes=[], cut=0, scripted=False)

    with project.LOCK:
        old = project.load(key)
        new = project.edit(key, change)
        return series.spread(key, old, new, moves)


def save_scene(key: str, asked: dict) -> None:
    def change(p):
        at = next((i for i, s in enumerate(p["scenes"]) if s["id"] == asked.get("id")), None)
        if at is None:
            raise ValueError("Không có cảnh này")
        now = p["scenes"][at]
        if asked.get("remove"):
            p["scenes"].pop(at)
            return
        if "voice" in asked:
            if not re.search(r"\w", str(asked["voice"])):
                raise ValueError("Lời đọc không được để trống. Muốn bỏ thì bấm Xóa cảnh")
            if str(asked["voice"]).strip() != now["voice"]:
                now.pop("doubt", None)
            now["voice"] = str(asked["voice"]).strip()[:6000]
        if asked.get("fine"):
            now.pop("doubt", None)
        if asked.get("undo") and now.get("before"):
            now["voice"] = now.pop("before")
            now.pop("doubt", None)
        if asked.get("effect") in ("", *story.EFFECTS):
            now["effect"] = asked["effect"]
        if "image" in asked:
            now["image"] = " ".join(str(asked["image"]).split())[:900]
        if "people" in asked:
            now["people"] = [n for n in dict.fromkeys(asked["people"]) if n in {q["name"] for q in p["people"]}][:4]
        if "place" in asked:
            now["place"] = str(asked["place"])[:80]
        if "panels" in asked and p.get("manga"):
            real = {x["id"] for x in p["panels"]}
            panels = [int(n) for n in asked["panels"] if int(n) in real][:12]
            if not panels:
                raise ValueError("Cảnh cần ít nhất một khung có thật, hãy xem số khung ở mục Các khung truyện")
            now["panels"] = panels
        if "quote" in asked and p.get("film"):
            number = int(asked["quote"] or 0)
            if number and not film.quoted(p, number):
                raise ValueError(f"Cảnh quay {number} không có câu thoại dùng được: cần có lời và dài không quá {film.QUOTE:.0f} giây")
            now["quote"] = number or None
        if "original" in asked:
            now.update(original=asked["original"] if asked["original"] in {a["id"] for a in p["art"]} else 0, error="")
            now.pop("borrowed", None)
            if now["original"]:
                now["picture"] = ""
        if asked.get("split"):  # tách thành hai cảnh ở giữa, tại chỗ hết câu
            lines = book.sentences(now["voice"], short=0)
            if len(lines) < 2:
                raise ValueError("Cảnh chỉ có một câu, không tách được")
            p["next"] = p.get("next", 0) + 1
            p["scenes"].insert(at + 1, {**now, "id": p["next"], "voice": "".join(lines[len(lines) // 2:]).strip(), "picture": "", "original": 0, "error": ""})
            if len(now.get("panels", [])) > 1:
                half = (len(now["panels"]) + 1) // 2
                p["scenes"][at + 1]["panels"], now["panels"] = now["panels"][half:], now["panels"][:half]
            now["voice"] = "".join(lines[:len(lines) // 2]).strip()

    project.edit(key, change)


def page(title: str, body: str, script: str = "", **data) -> bytes:
    known = json.dumps({"token": TOKEN, **data}, ensure_ascii=False).replace("<", "\\u003c")
    return f"""<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{escape(title)}</title>
<link rel="stylesheet" href="/static/style.css"><header><a class="logo" href="/">Novel<b>Reel</b></a><nav><a href="/">Dự án</a><a href="/settings">Cài đặt</a></nav></header>
<main>{body}</main><div id="bar" hidden><span id="message"></span><button id="stop">Dừng</button></div>
<div id="ask" hidden><b>Cần bạn dán sang ứng dụng AI</b><p>1. Chép lời nhắc, dán vào ChatGPT, Claude hoặc Gemini trên web.<br>2. Chép trọn câu trả lời, dán vào đây.</p>
<button id="copy">Chép lời nhắc</button><textarea id="reply" rows="5" placeholder="Dán câu trả lời của AI"></textarea><button id="send" class="main">Gửi câu trả lời</button><p id="ask-note"></p></div>
<script>const APP={known}</script><script src="/static/app.js"></script>{f'<script src="/static/{script}"></script>' if script else ''}</html>""".encode()


def home() -> bytes:
    rows = "".join(f'<a class="card" href="/p/{p["key"]}"><b>{escape(p["title"] or "")}{f" - Phần {p['part']}" if p.get("part") else ""}</b><span>{escape(project.MODES.get(p["mode"], ""))}, {p["scenes"]} cảnh'
                   f'{", đã có video" if p["video"] else ""}</span></a>' for p in project.every())
    modes = "".join(f'<option value="{k}"{" selected" if k == "quick" else ""}>{escape(v)}</option>' for k, v in project.MODES.items())
    return page("NovelReel", f"""<h1>Biến truyện và phim thành video review</h1>
<form id="new" class="panel">
<label class="wide">File truyện hoặc phim <input type="file" name="book" accept="{",".join((*book.KINDS, ".cbz", ".zip", *film.KINDS))}" required><small>Tiểu thuyết: {", ".join(k[1:].upper() for k in book.KINDS)}. Truyện tranh: CBZ, ZIP, PDF, EPUB; mỗi thư mục trong file nén là một chương. Phim: MP4, MKV, MOV, WEBM, AVI</small></label>
<label>Loại <select name="kind"><option value="novel">Tiểu thuyết, AI vẽ tranh</option><option value="manga">Truyện tranh, dùng khung có sẵn</option><option value="film">Phim, anime, dùng cảnh trong phim</option></select></label>
<label class="wide" data-for="film">Phụ đề (không bắt buộc) <input type="file" name="subs" accept="{",".join(film.SUBS)}"><small>Bỏ trống thì dùng phụ đề có sẵn trong phim; không có nữa thì máy tự nghe, lần đầu tải khoảng 2 GB</small></label>
<label data-for="manga">Chiều đọc <select name="direction"><option value="rtl">Phải sang trái (manga Nhật)</option><option value="ltr">Trái sang phải (comic, manhua)</option><option value="down">Trên xuống (webtoon)</option></select></label>
<label class="wide" data-for="novel">Tranh gốc (không bắt buộc) <input type="file" name="art" accept="image/*" multiple><small>Đặt tên file theo tên nhân vật thì khớp chính xác nhất, ví dụ <i>Lan Anh.jpg</i></small></label>
<label class="wide">Tiếp theo của <select name="after"><option value="">Truyện mới</option>{"".join(f'<option value="{p["key"]}">{escape(p["title"] or "")}{" - Phần " + str(p["part"]) if p.get("part") else ""}</option>' for p in project.every() if p["scripted"])}</select><small>Chọn khi file này kể tiếp một video đã làm: giữ nhân vật, xưng hô, tranh mẫu, nét vẽ và mạch chuyện</small></label>
<label>Tên truyện <input name="title" placeholder="lấy từ file"></label>
<label>Chế độ <select name="mode">{modes}</select></label>
<label>Khổ video <select name="shape"><option value="wide">Ngang 16:9</option><option value="tall">Dọc 9:16</option></select></label>
<label>Số phút (review) <input name="minutes" type="number" min="0" max="180" step="0.5" placeholder="tự chọn"></label>
<label data-for="novel manga">Từ chương <input name="first" type="number" min="1" value="1"></label>
<label data-for="novel manga">Đến chương <input name="last" type="number" min="1" placeholder="tự chọn"></label>
<label>Ngôn ngữ lời đọc <input name="language" value="tiếng Việt"></label>
<label class="check" data-for="novel"><input type="checkbox" name="translate" value="1"> Chế độ đầy đủ: truyện đang ở tiếng khác, hãy dịch</label>
<label>Kết truyện (review) <select name="spoil"><option value="all">Kể hết</option><option value="hint">Chỉ gợi mở</option><option value="none">Giấu hoàn toàn</option></select></label>
<label>Quyền dùng truyện <select name="rights"><option value="">Chưa chọn</option>{"".join(f'<option value="{k}">{v}</option>' for k, v in project.RIGHTS.items())}</select></label>
<label class="wide">Nhận xét của bạn (review) <textarea name="opinion" rows="2" placeholder="Bạn thích, chê hay nghĩ gì về truyện? AI sẽ đưa vào video đúng ý bạn"></textarea></label>
<label class="wide">Ghi chú cho AI <textarea name="notes" rows="2" placeholder="Bối cảnh, xưng hô, điều cần nhấn mạnh hoặc tránh tiết lộ"></textarea></label>
<button class="main">Tạo dự án</button><p class="wide note">Chỉ dùng truyện, tranh và phim bạn có quyền dùng. Chế độ đầy đủ đọc nguyên văn nên cần được tác giả cho phép nếu bạn đăng công khai.</p></form>
<h2>Đã tạo</h2><div class="cards">{rows or "<p>Chưa có dự án nào.</p>"}</div>""", "home.js")


def settings_page() -> bytes:
    return page("Cài đặt · NovelReel", '<h1>Cài đặt</h1><div id="settings"></div><p class="row"><button id="save" class="main">Lưu</button>'
                '<button id="check">Thử các nguồn AI đọc chữ</button><button id="test-image">Vẽ thử một tranh</button>'
                + ("" if vieneu.ready() else '<button id="vieneu" title="Tải khoảng 300 MB, chạy ngay trên máy này">Cài giọng VieNeu</button>') + '</p><div id="result"></div>', "settings.js", groups=settings.current())


class Server(ThreadingHTTPServer):
    daemon_threads = True


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _local(self) -> bool:
        # Chặn DNS rebinding: chỉ nhận yêu cầu gửi tới địa chỉ máy này.
        if self.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost"):
            return True
        self.send_error(403)
        return False

    def _send(self, body: bytes, kind: str, code: int = 200) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, code: int = 200) -> None:
        self._send(json.dumps(data, ensure_ascii=False).encode(), "application/json", code)

    def _fail(self, code: int, text: str) -> None:
        self._json({"error": text}, code)

    def _file(self, path: Path) -> None:
        """Hỗ trợ Range để trình duyệt tua được video."""
        size = path.stat().st_size
        first, last = 0, size - 1
        wanted = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        if wanted and int(wanted.group(1)) < size:
            first, last = int(wanted.group(1)), min(last, int(wanted.group(2) or last))
        else:
            wanted = None
        self.send_response(206 if wanted else 200)
        self.send_header("Content-Type", KINDS.get(path.suffix, "application/octet-stream"))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(last - first + 1))
        if wanted:
            self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
        self.end_headers()
        with path.open("rb") as handle:
            handle.seek(first)
            left = last - first + 1
            while left > 0 and (chunk := handle.read(min(left, 1 << 20))):
                self.wfile.write(chunk)
                left -= len(chunk)

    def do_GET(self):
        if not self._local():
            return
        parts = unquote(urlsplit(self.path).path).strip("/").split("/")
        try:
            if parts == [""]:
                return self._send(home(), "text/html; charset=utf-8")
            if parts == ["settings"]:
                return self._send(settings_page(), "text/html; charset=utf-8")
            if parts == ["hello"]:
                return self._json({"app": "NovelReel"})
            if parts == ["status"]:
                return self._json({**STATE, "ask": llm.ASKING["id"] if llm.ASKING["prompt"] else 0})
            if len(parts) == 2 and parts[0] == "static" and (STATIC / parts[1]).name == parts[1] and (STATIC / parts[1]).is_file():
                return self._send((STATIC / parts[1]).read_bytes(), KINDS[Path(parts[1]).suffix])
            if len(parts) == 2 and parts[0] == "p":
                return self._send(page(project.load(parts[1])["title"] + " · NovelReel", '<div id="project"></div>', "project.js", key=parts[1]), "text/html; charset=utf-8")
            if len(parts) == 2 and parts[0] == "data":
                return self._json(view(parts[1]))
            if len(parts) == 3 and parts[0] == "result" and parts[2] in RESULTS:
                return self._file(project.folder(parts[1]) / parts[2])
            if len(parts) == 4 and parts[0] == "crop" and parts[2].isdigit():
                art = next(a for a in project.load(parts[1])["art"] if a["id"] == int(parts[2]))
                return self._send(images.sample(parts[1], {**art, "box": (art.get("boxes") or {}).get(parts[3])}, 500), "image/jpeg")
            if len(parts) == 4 and parts[0] == "file" and parts[2] in ("art", "pictures", "panels") and re.fullmatch(r"[\w-]+\.jpg", parts[3]):
                return self._file(project.folder(parts[1]) / parts[2] / parts[3])
        except (BrokenPipeError, ConnectionError):
            return
        except (ValueError, KeyError, FileNotFoundError, StopIteration):
            pass
        self.send_error(404)

    def do_POST(self):
        if not self._local():
            return
        url = urlsplit(self.path)
        length = int(self.headers.get("Content-Length", 0))
        movie = url.path == "/new" and film.is_film(Path(parse_qs(url.query).get("name", [""])[0]))
        if length > (MAX_FILM if movie else MAX_UPLOAD):
            return self._refuse(413, "File quá lớn", length)
        if movie:
            return self._film({k: v[0] for k, v in parse_qs(url.query).items()}, length)
        body = self.rfile.read(length)
        if self.headers.get("X-Token") != TOKEN:
            return self._fail(403, "Hãy tải lại trang rồi thử lại")
        parts = url.path.strip("/").split("/")
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            if parts == ["new"]:
                return self._json({"key": self._new(query, body)})
            if parts[0] == "subs" and len(parts) == 2:
                if STATE["running"] and STATE["key"] == parts[1]:
                    raise Busy("Đang xử lý phim này, hãy dừng trước")
                return self._json({"lines": film.add_subs(parts[1], query.get("name", ""), body)})
            if parts[0] == "colab-result" and len(parts) == 2:
                if STATE["running"] and STATE["key"] == parts[1]:
                    raise Busy("Đang xử lý truyện này, hãy chờ hoặc dừng trước")
                good, left = colab.bring(parts[1], body)
                return self._json({"note": f"Đã nhận {good} tranh" + (f", còn thiếu {left}" if left else "")})
            if parts[0] in ("art", "picture") and len(parts) == 2:
                if parts[0] == "art":
                    return self._json(project.add_art(parts[1], body, query.get("name", "")))
                picture = book.usable(body)
                if not picture:
                    raise ValueError(f"Ảnh hỏng hoặc nhỏ hơn {book.SMALLEST} điểm ảnh")
                images.keep(parts[1], int(query["scene"]), picture)
                return self._json({})
            asked = json.loads(body or b"{}")
            if not isinstance(asked, dict):
                raise ValueError("Dữ liệu không hợp lệ")
            return self._json(self._do(parts, asked) or {})
        except Busy as error:
            self._fail(409, str(error))
        except (ValueError, RuntimeError) as error:
            self._fail(400, str(error) if not isinstance(error, json.JSONDecodeError) else "Dữ liệu không hợp lệ")
        except (KeyError, TypeError, AttributeError):
            self._fail(400, "Dữ liệu không hợp lệ")
        except ConnectionError:  # người dùng đã rời trang
            pass
        except Exception as error:
            log.exception("Yêu cầu lỗi")
            self._fail(502, f"{type(error).__name__}, hãy thử lại")

    def _refuse(self, code: int, text: str, left: int) -> None:
        """Trả lời rồi nhận nốt phần đang gửi. Đóng ngay thì trình duyệt chỉ thấy lỗi mạng, không thấy lý do."""
        self.close_connection = True
        try:
            self._fail(code, text)
            self.wfile.flush()
            until = time.monotonic() + 20
            while left > 0 and time.monotonic() < until and (chunk := self.rfile.read(min(left, 1 << 20))):
                left -= len(chunk)
        except OSError:
            pass

    def _film(self, query: dict, length: int) -> None:
        """Phim nặng hàng GB nên ghi thẳng ra đĩa, không giữ trong bộ nhớ."""
        if self.headers.get("X-Token") != TOKEN:
            return self._refuse(403, "Hãy tải lại trang rồi thử lại", length)
        path = config.data_dir() / f"upload-{secrets.token_hex(4)}{Path(query['name']).suffix.lower()}"
        try:
            with path.open("wb") as out:
                left = length
                while left > 0 and (chunk := self.rfile.read(min(left, 1 << 20))):
                    out.write(chunk)
                    left -= len(chunk)
            if left:
                raise ValueError("Phim tải lên chưa trọn, hãy thử lại")
            self._json({"key": self._create(path, query)})
        except (ValueError, RuntimeError) as error:
            self._fail(400, str(error))
        except ConnectionError:
            pass
        except OSError as error:
            log.exception("Không lưu được phim")
            self.close_connection = True
            self._fail(507, "Không lưu được phim, hãy kiểm tra dung lượng ổ đĩa" if error.errno == 28 else "Không lưu được phim")
        finally:
            path.unlink(missing_ok=True)

    def _new(self, query: dict, body: bytes) -> str:
        suffix = Path(query.get("name", "")).suffix.lower()
        comics = query.get("kind") == "manga" or suffix in (".cbz", ".zip", ".cbr", ".rar")
        if not comics and suffix not in book.KINDS:
            raise ValueError(f"Chỉ nhận file {', '.join(book.KINDS)}")
        if not re.fullmatch(r"\.[a-z0-9]{1,5}", suffix):
            raise ValueError("Tên file thiếu đuôi")
        path = config.data_dir() / f"upload-{secrets.token_hex(4)}{suffix}"
        path.write_bytes(body)
        try:
            return self._create(path, query, comics)
        finally:
            path.unlink(missing_ok=True)

    def _create(self, path: Path, query: dict, comics: bool = False) -> str:
        return project.create(path, query.get("title") or Path(query["name"]).stem * (path.suffix != ".epub"), query.get("mode", "quick"), query.get("shape", "wide"),
                              query.get("language", ""), query.get("translate") == "1", float(query.get("minutes") or 0), int(query.get("first") or 1),
                              int(query.get("last") or 0), query.get("notes", ""), spoil=query.get("spoil", "all"), opinion=query.get("opinion", ""), rights=query.get("rights", ""), manga=comics, direction=query.get("direction", "rtl"), after=query.get("after", ""))

    def _do(self, parts: list[str], asked: dict):
        name, key = parts[0], parts[1] if len(parts) == 2 else ""
        if name == "stop":
            if not stop.request():
                raise ValueError("Không có việc nào đang chạy")
        elif name == "prompt":
            return dict(llm.ASKING)
        elif name == "answer":
            llm.answer(asked.get("id"), asked.get("text"))
        elif name == "settings":
            if STATE["running"]:
                raise Busy("Chờ việc đang chạy xong rồi hãy đổi cài đặt")
            settings.save(asked)
        elif name == "install-vieneu":
            launch("", lambda: vieneu.install() or "Đã cài giọng VieNeu. Hãy chọn nguồn giọng vieneu rồi bấm Lưu")
        elif name == "check-ai":
            return {"result": llm.check()}
        elif name == "test-image":
            source = images.source()
            if not source:
                raise ValueError("Chưa có nguồn vẽ tranh nào có khóa. Dán khóa rồi bấm Lưu trước")
            if source == "kaggle":
                return {"note": f"Đã nối được tài khoản Kaggle {remote.account()}. Vẽ thật cần mở máy GPU nên hãy thử ngay với một dự án nhỏ"}
            data = images.checked(images.SOURCES[source]("A young swordswoman with short silver hair standing on a windy hill at sunset. " + images.STYLE + ". No text.", [], False))
            return {"picture": images._uri(data), "source": source}
        elif name == "voices":
            language = str(asked.get("language") or "")
            return {"voices": tts.voices(language), "default": tts.DEFAULTS[tts.code(language)] if config.get("VOICE_ENGINE", "edge") == "edge" else ""}
        elif name == "try-voice" and key:
            data = project.load(key)
            text = tts.spoken(data["scenes"][0]["voice"])[:220] if data["scenes"] else "Đêm ấy mưa rất to. Cô bé đứng dưới mái hiên, khẽ hỏi: Cậu có nghe thấy gì không?"
            path = config.data_dir() / f"try-{secrets.token_hex(4)}.mp3"
            try:
                tts.speak(text, path, str(asked.get("voice") or "")[:200], str(asked.get("language") or data["language"]), str(asked.get("says") or "")[:5000])
                return {"audio": "data:audio/mpeg;base64," + base64.b64encode(path.read_bytes()).decode()}
            finally:
                for left in (path, path.with_suffix(".json"), path.with_suffix(".part")):
                    left.unlink(missing_ok=True)
        elif name == "follow" and key:
            return {"key": project.follow(key)}
        elif name == "colab" and key:
            return {"notebook": colab.notebook(key)}
        elif name == "run" and key:
            only = asked.get("only")
            start(key, str(asked.get("step")), [int(n) for n in only] if only else None)
        elif name == "save" and key:
            if STATE["running"] and STATE["key"] == key and {"mode", "first", "last"} & set(asked):
                raise Busy("Đang xử lý truyện này, hãy dừng trước khi đổi chế độ hoặc chương")
            return {"also": save(key, asked)}
        elif name == "scene" and key:
            save_scene(key, asked)
        elif name == "rewrite" and key:
            return story.rewrite(key, asked["id"], str(asked.get("request") or ""))
        elif name == "describe" and key:
            data = project.load(key)
            scene = next((s for s in data["scenes"] if s["id"] == asked["id"]), None)
            if not scene:
                raise ValueError("Không có cảnh này")
            art, notes = images.references(data, scene)
            return {"prompt": images.describe(data, scene, notes), "art": [a["file"] for a in art]}
        elif name == "delete" and key:
            if STATE["running"] and STATE["key"] == key:
                raise Busy("Đang xử lý truyện này, hãy dừng trước")
            project.remove(key)
        else:
            raise ValueError("Không có chức năng này")


def running(port: int) -> bool:
    try:
        with urlopen(f"http://127.0.0.1:{port}/hello", timeout=2) as reply:
            return json.load(reply).get("app") == "NovelReel"
    except (OSError, ValueError, AttributeError):
        return False


def serve(port: int = 8777, open_page: bool = False, host: str = "127.0.0.1") -> None:
    address = f"http://127.0.0.1:{port}"
    if running(port):
        print(f"NovelReel đang chạy sẵn ở {address}")
        if open_page:
            webbrowser.open(address)
        return
    logging.getLogger("novelreel").addHandler(Progress(logging.INFO))
    server = Server((host, port), Handler)
    print(f"Mở {address}  (Ctrl+C để dừng)")
    if open_page:
        threading.Timer(0.3, webbrowser.open, (address,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
