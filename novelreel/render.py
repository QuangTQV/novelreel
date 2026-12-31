"""Dựng video: tranh chuyển động chậm và hòa vào nhau, giọng đọc, phụ đề, nhạc nền."""

import hashlib
import json
import logging
import os
import random
import re
import subprocess
from functools import lru_cache
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from . import comic, config, depth, effects, faults, film, images, project, publish, stop, story, tts, vieneu
from . import sound as soundscape

log = logging.getLogger("novelreel.render")
FPS = 30
FADE = 0.7
EARLY = 0.15  # khung hiện ra sớm hơn chữ nhắc tới nó chừng này giây
BRIEF = 1.0  # khung truyện tranh nào cũng được nhìn ít nhất chừng này giây
PAUSE = 0.35  # nghỉ sau mỗi cảnh
CHAPTER_PAUSE = 1.2
FONTS = ("C:/Windows/Fonts/segoeuib.ttf", "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
         "/System/Library/Fonts/Supplemental/Arial Bold.ttf")
LONG = 10  # giữ một tranh lâu hơn chừng này giây thì đổi góc máy
SHIFT = 0.011  # tiền cảnh lệch hậu cảnh nhiều nhất chừng này bề ngang
cv2.setNumThreads(1)  # đã chia việc theo từng khung hình
QUIET = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def ffmpeg(*args, cwd=None) -> str:
    done = stop.run([imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-y", *map(str, args)], cwd=cwd, text=True, encoding="utf-8", errors="replace")
    if done.returncode:
        raise RuntimeError("ffmpeg lỗi: " + " ".join(done.stderr.strip().splitlines()[-2:])[-300:])
    return done.stderr


def seconds_of(path: Path) -> float:
    """Độ dài thật, đo bằng cách giải mã hết, vì mp3 ghép từng mẩu hay ghi sai độ dài."""
    found = re.findall(r"time=(\d+):(\d+):([\d.]+)", ffmpeg("-i", path, "-f", "null", "-"))
    if not found:
        raise RuntimeError("File giọng đọc hỏng")
    hours, minutes, seconds = found[-1]
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def voice_file(key: str, data: dict, scene: dict) -> Path:
    """Tên file theo nội dung: sửa lời, đổi giọng thì đọc lại, còn không thì dùng lại."""
    parts = [scene["voice"], data["voice"], data["language"], config.get("VOICE_ENGINE", "edge"), config.get("VOICE_SPEED", "+0")]
    said, spans = tts.pronounce(scene["voice"], data.get("says", ""))
    if spans:
        parts.append(said)
    return project.folder(key) / "voice" / (hashlib.sha256("\0".join(parts).encode()).hexdigest()[:20] + ".mp3")


def speak(key: str, scenes: list[dict] | None = None) -> None:
    data = project.load(key)
    todo = list({voice_file(key, data, s): s for s in scenes or data["scenes"]}.items())
    todo = [(path, s) for path, s in todo if not path.exists()]
    done = []

    def one(item):
        tts.speak(item[1]["voice"], item[0], data["voice"], data["language"], data.get("says", ""))
        done.append(1)
        log.info("Đang tạo giọng đọc %s/%s", len(done), len(todo))

    try:
        stop.each(one, todo, 3)
    finally:
        vieneu.close()  # trả lại bộ nhớ trước khi dựng hình


# --- phụ đề ---

def spots(text: str, words: list) -> list[tuple[int, float, float]]:
    """(vị trí ký tự, bắt đầu, kết thúc) của từng từ giọng đọc báo về, tìm lần lượt trong lời đọc gốc."""
    out, at, low = [], 0, text.lower()
    for word, start, end in words:
        found = low.find(word.lower(), at)
        if found < 0 or found - at > 60:
            continue
        out.append((found, start, end))
        at = found + len(word)
    return out


def captions(text: str, words: list, duration: float, room: int) -> list[tuple[str, float, float]]:
    """Cắt lời đọc thành phụ đề không quá `room` ký tự, ưu tiên ngắt ở dấu câu, canh giờ theo mốc từng từ."""
    text = tts.spoken(text)
    pieces, start = [], 0
    while start < len(text):
        rest = text[start:]
        if len(rest) <= room:
            cut = len(rest)
            stops = [m.end() for m in re.finditer(r"[.!?…。！？]+[\"”’»」』)]*\s*", rest)]
            if stops and stops[0] < len(rest) and stops[0] >= 12:
                cut = stops[0]
        else:
            window = rest[:room + 1]
            marks = [m.end() for m in re.finditer(r"[.!?…。！？]+[\"”’»」』)]*\s*", window)] or [m.end() for m in re.finditer(r"[,;:，、—–]\s*", window) if m.end() > room // 3]
            if marks and marks[-1] > room // 4:
                cut = marks[-1]
            else:  # câu dài không có dấu ngắt: chia đều để dòng sau không rớt lại một hai chữ
                whole = next((m.end() for m in re.finditer(r"[.!?…。！？,;:，、—–]", rest)), len(rest))
                even = min(room, -(-whole // -(-whole // room)) + 4)
                cut = window.rfind(" ", room // 3, even + 1) + 1 or window.rfind(" ") + 1 or room
        pieces.append((start, start + cut))
        start += cut
    known = spots(text, words)
    out = []
    for a, b in pieces:
        begin = next((s for at, s, _ in known if a <= at < b), None)
        out.append([text[a:b].strip(), begin if begin is not None else duration * a / max(1, len(text))])
    lines = []
    for n, (line, begin) in enumerate(out):
        begin = 0.0 if n == 0 else max(begin, lines[-1][1] + 0.2)
        if lines:
            lines[-1][2] = begin
        lines.append([line, begin, duration])
    return [(line, round(a, 3), round(b, 3)) for line, a, b in lines if line and b > a]


def lit(text: str, words: list, lines: list) -> list[tuple]:
    """Chia từng dòng phụ đề theo chữ đang đọc: [(dòng, bắt đầu, kết thúc, (đầu, cuối của chữ sáng))]. Không biết mốc từng chữ thì để nguyên dòng."""
    text, out, at = tts.spoken(text), [], 0
    known = spots(text, words)
    for line, a, b in lines:
        begin = text.find(line, at)
        inside = [(where - begin, s) for where, s, _ in known if begin <= where < begin + len(line)] if begin >= 0 else []
        if not inside:
            out.append((line, a, b))
            continue
        at = begin + len(line)
        starts = [a, *(min(max(a, s), b) for _, s in inside[1:]), b]
        for n, (where, _) in enumerate(inside):
            gap = re.search(r"\s", line[where:])
            end = min(where + gap.start() if gap else len(line), inside[n + 1][0] if n + 1 < len(inside) else len(line))
            if starts[n + 1] - starts[n] > 0.02:
                out.append((line, starts[n], starts[n + 1], (where, end)))
            else:
                starts[n + 1] = starts[n]
    return out


def _clock(t: float, mark: str = ",") -> str:
    ms = round(t * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}{mark}{ms % 1000:03d}"


def srt(lines: list) -> str:
    return "\n".join(f"{n}\n{_clock(a)} --> {_clock(b)}\n{text}\n" for n, (text, a, b) in enumerate(lines, 1))


def ass(lines: list, titles: list, size: tuple[int, int], boxed: bool = False, top: tuple[str, float] | None = None) -> str:
    """lines: (chữ, bắt đầu, kết thúc) và có thể thêm (đầu, cuối) của chữ đang đọc để tô sáng. boxed: nền tối sau phụ đề, để đọc được khi đè lên bóng thoại của truyện tranh. top: (tên, số giây) hiện suốt ở đầu video ngắn."""
    width, height = size
    tall = height > width
    face, letter = config.get("SUBTITLE_FONT", "Segoe UI" if os.name == "nt" else "Noto Sans"), round(min(size) * (0.058 if tall else 0.052))
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Line,{face},{letter},&H00FFFFFF,&H00FFFFFF,{'&H38141414' if boxed else '&H00141414'},&H80000000,-1,0,0,0,100,100,0,0,{'3,9,0' if boxed else '1,3.5,1.5'},2,{width // 12},{width // 12},{round(height * (0.17 if tall else 0.055))},1
Style: Title,{face},{round(letter * 1.35)},&H00FFFFFF,&H00FFFFFF,&H00141414,&H80000000,-1,0,0,0,100,100,1,0,1,4,2,5,{width // 10},{width // 10},0,1
Style: Top,{face},{round(letter * 1.1)},&H00FFFFFF,&H00FFFFFF,&H30141414,&H80000000,-1,0,0,0,100,100,0,0,3,14,0,8,{width // 10},{width // 10},{round(height * 0.09)},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    stamp = lambda t: f"{int(t // 3600)}:{int(t // 60 % 60):02d}:{t % 60:05.2f}"
    clean = lambda t: t.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")
    glow = lambda t, mark: clean(t[:mark[0]]) + r"{\c&H4DE1FF&}" + clean(t[mark[0]:mark[1]]) + r"{\c&HFFFFFF&}" + clean(t[mark[1]:])
    rows = [f"Dialogue: 0,{stamp(a)},{stamp(b)},Line,,0,0,0,,{glow(t, *mark) if mark else clean(t)}" for t, a, b, *mark in lines]
    rows += [f"Dialogue: 1,{stamp(a)},{stamp(b)},Title,,0,0,0,,{{\\fad(400,400)}}{clean(t)}" for t, a, b in titles]
    rows += [f"Dialogue: 1,{stamp(0)},{stamp(top[1])},Top,,0,0,0,,{clean(top[0])}"] if top else []
    return head + "\n".join(rows) + "\n"


# --- hình ---

def thin(found: list, most: int) -> list:
    """Bỏ bớt cho kịp nhìn, giữ khung đầu và khung cuối vì cao trào hay nằm ở cuối."""
    if len(found) <= most:
        return found
    return [found[round(n * (len(found) - 1) / (most - 1))] for n in range(most)] if most > 1 else found[-1:]


def moments(text: str, words: list, length: float, phrases: list[str]) -> list[float]:
    """Giây từng khung hiện ra: đúng lúc giọng đọc tới cụm từ của khung đó. Khung không khớp được thì chia đều khoảng giữa."""
    count, known, low = len(phrases), spots(text, words), text.lower()
    least = min(BRIEF, length / count)
    out: list[float | None] = [0.0] + [None] * (count - 1)
    at, last = 0, 0
    for n in range(1, count):
        found = low.find(phrases[n].lower(), at) if phrases[n] else -1
        begin = next((s for where, s, _ in known if where >= found), None) if found >= 0 else None
        if begin is None:
            continue
        begin -= EARLY
        if begin >= out[last] + least * (n - last) and begin <= length - least * (count - n):
            out[n], at, last = begin, found + 1, n
    marks = [n for n, t in enumerate(out) if t is not None] + [count]
    for a, b in zip(marks, marks[1:]):
        end = out[b] if b < count else length
        for n in range(a + 1, b):
            out[n] = out[a] + (end - out[a]) * (n - a) / (b - a)
    return out


def soften(shots: list) -> list:
    """Hòa hình không được dài hơn nửa khung, và chuyển động của khung trước chạy tiếp cho tới khi tan hết."""
    for before, shot in zip(shots, shots[1:]):
        shot.fade = min(shot.fade, (shot.end - shot.start) / 2)
        before.tail = shot.fade
    return shots


class Shot:
    """Một tranh trong một khoảng thời gian, kèm chuyển động chậm."""
    fade = tail = FADE  # giây hòa từ hình trước vào, giây còn chạy tiếp sau khi hình sau hiện ra

    def __init__(self, path: Path, size: tuple[int, int], start: float, end: float, number: int, effect: str = "", close: bool = False, faces: list | None = None):
        self.path, self.size, self.start, self.end, self.number, self.effect, self.close, self.faces = path, size, start, end, number, effect, close, faces
        self.ready, self.near = None, None

    def prepare(self) -> None:
        width, height = self.size
        with Image.open(self.path) as opened:
            picture = ImageOps.exif_transpose(opened).convert("RGB")
        fit = max(width / picture.width, height / picture.height)
        kept = width * height / (picture.width * fit * picture.height * fit)
        if kept < 0.6:  # khác khổ quá nhiều (tranh đứng trong khung ngang): giữ trọn tranh trên nền mờ
            back = ImageOps.fit(picture, (width // 8, height // 8)).filter(ImageFilter.GaussianBlur(6)).resize(self.size, Image.BICUBIC)
            back = ImageEnhance.Brightness(back).enhance(0.45)
            scale = min(width * 0.94 / picture.width, height * 0.94 / picture.height)
            front = picture.resize((round(picture.width * scale), round(picture.height * scale)), Image.LANCZOS)
            back.paste(front, ((width - front.width) // 2, (height - front.height) // 2))
            self.ready, self.moves = np.asarray(back), ("in", "out")
        else:
            scale = fit * 1.12  # dư ra để lia mà không lộ mép
            self.near = depth.near(self.path)
            self.ready = np.asarray(picture.resize((round(picture.width * scale), round(picture.height * scale)), Image.LANCZOS))
            self.moves = ("in", "right", "out", "left", "up", "in", "down", "out")

    def span(self, across: bool, room: float, view: float) -> tuple[float, float]:
        """Góc khung nhìn được đi từ đâu tới đâu mà mặt nhân vật không ra ngoài."""
        room = max(0.0, room)
        if not self.faces or len(self.moves) == 2:  # tranh giữ trọn trên nền mờ thì tọa độ mặt không còn đúng
            return 0.0, room
        size = self.ready.shape[1 if across else 0]
        first, last = self.faces[0 if across else 1] * size, self.faces[2 if across else 3] * size
        low, high = max(0.0, last + 0.04 * view - view), min(room, first - 0.04 * view)
        if low <= high:
            return low, high
        middle = min(room, max(0.0, (first + last - view) / 2))
        return middle, middle

    def frame(self, now: float) -> np.ndarray:
        picture, (width, height) = self.ready, self.size
        tall, wide = picture.shape[:2]
        full = min(wide / width, tall / height)  # khung nhìn rộng nhất còn nằm trong tranh
        move = self.moves[self.number % len(self.moves)]
        progress = min(1, max(0, (now - self.start) / (self.end - self.start + self.tail)))
        progress = progress * progress * (3 - 2 * progress)
        if move in ("left", "right", "up", "down"):  # lia mà vẫn giữ mặt nhân vật trong khung; không còn chỗ lia thì phóng chậm
            side = move in ("left", "right")
            low, high = self.span(side, (wide if side else tall) - (width if side else height) * full / 1.08, (width if side else height) * full / 1.08)
            move = move if high - low > 0.04 * (wide if side else tall) else "in"
        zoom = 1.0
        if self.close:
            move, zoom = "close", 1.3 + 0.07 * progress
        elif move in ("in", "out"):
            zoom = 1 + 0.09 * (progress if move == "in" else 1 - progress)
        elif len(self.moves) > 2:
            zoom = 1.08
        ratio = full / zoom
        room_x, room_y = wide - width * ratio, tall - height * ratio
        x, y = room_x / 2, room_y / 2
        if self.close:
            if self.faces:  # đầu nhân vật nằm khoảng một phần ba phía trên khung
                left, top, right, bottom = self.faces
                at, lowest = ((left + right) / 2, (top + bottom) / 2), top * tall - height * ratio * 0.05
            else:  # chưa biết mặt ở đâu: đầu thường nằm nửa trên tranh nên đừng hạ khung xuống nhiều
                at, lowest = depth.subject(self.near), room_y * 0.3
            x = min(room_x, max(0, at[0] * wide - width * ratio / 2))
            y = min(room_y, max(0, min(lowest, at[1] * tall - height * ratio * 0.38)))
        else:
            (left, right), (top, bottom) = self.span(True, room_x, width * ratio), self.span(False, room_y, height * ratio)
            x, y = min(right, max(left, x)), min(bottom, max(top, y))
            if move in ("left", "right"):
                x = left + (right - left) * (progress if move == "right" else 1 - progress)
            if move in ("up", "down"):
                y = top + (bottom - top) * (progress if move == "down" else 1 - progress)
        # Tọa độ là số thực nên chuyển động mượt, không rung từng điểm ảnh.
        x, y = x + ratio / 2 - 0.5, y + ratio / 2 - 0.5
        if self.near is None:
            image = cv2.warpAffine(picture, np.float64([[ratio, 0, x], [0, ratio, y]]), self.size, flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
        else:
            a, b = self.near.shape[1] / wide, self.near.shape[0] / tall
            near = cv2.warpAffine(self.near, np.float64([[ratio * a, 0, x * a], [0, ratio * b, y * b]]), self.size, flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
            sway = (2 * progress - 1) * SHIFT * width * ratio * (1 if self.number % 2 else -1)
            columns, rows = grid(width, height)
            image = cv2.remap(picture, columns * np.float32(ratio) + np.float32(x) + (near - np.float32(0.5)) * np.float32(sway), rows * np.float32(ratio) + np.float32(y),
                              cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)
        return effects.add(image, self.effect, now)


class Panel:
    """Một khung truyện tranh trên nền mờ: khung cao thì cuộn dọc, khung dẹt thì lia ngang, còn lại phóng chậm về phía nhân vật."""
    fade = tail = FADE

    def __init__(self, path: Path, size: tuple[int, int], start: float, end: float, number: int, right_to_left: bool = True, bodies: list | None = None):
        body = max(bodies, key=lambda b: (b[2] - b[0]) * (b[3] - b[1])) if bodies else None
        self.focus = ((body[0] + body[2]) / 2, body[1] + (body[3] - body[1]) * 0.15) if body else (0.5, 0.5)
        self.path, self.size, self.start, self.end, self.number, self.right_to_left, self.ready = path, size, start, end, number, right_to_left, None

    def prepare(self) -> None:
        width, height = self.size
        with Image.open(self.path) as opened:
            picture = opened.convert("RGB")
        back = ImageOps.fit(picture, (width // 8, height // 8)).filter(ImageFilter.GaussianBlur(6)).resize(self.size, Image.BICUBIC)
        self.back = np.asarray(ImageEnhance.Brightness(back).enhance(0.4))
        wide, tall = picture.size
        scale, room = min(width * 0.94 / wide, height * 0.92 / tall, 3), (self.end - self.start + self.tail) * 0.2  # quãng lia tối đa, để mắt kịp nhìn
        self.move = "zoom"
        if wide * scale < width * 0.5:
            bigger = min(width * (0.56 if width > height else 0.94) / wide, height * (0.96 + room) / tall, 3)
            if tall * bigger > height * 1.04:
                self.move, scale = "down", bigger
        elif tall * scale < height * 0.5:
            bigger = min(height * 0.62 / tall, width * (0.96 + room) / wide, 3)
            if wide * bigger > width * 1.04:
                self.move, scale = "side", bigger
        self.ready = np.asarray(picture.resize((max(1, round(wide * scale)), max(1, round(tall * scale))), Image.LANCZOS))

    def frame(self, now: float) -> np.ndarray:
        (width, height), (tall, wide) = self.size, self.ready.shape[:2]
        progress = min(1, max(0, (now - self.start) / (self.end - self.start + self.tail)))
        progress = progress * progress * (3 - 2 * progress)
        zoom, x, y = 1.0, (width - wide) / 2, (height - tall) / 2
        if self.move == "zoom":
            zoom = 1 + 0.07 * (progress if self.number % 2 == 0 else 1 - progress)
            x, y = x - (zoom - 1) * wide * self.focus[0], y - (zoom - 1) * tall * self.focus[1]
        elif self.move == "down":
            y = height * 0.02 + progress * (height * 0.96 - tall)
        else:
            along = 1 - progress if self.right_to_left else progress
            x = width * 0.02 + along * (width * 0.96 - wide)
        # Tọa độ là số thực nên chuyển động mượt, không rung từng điểm ảnh.
        image = self.back.copy()
        a, b = max(0, int(x) - 1), max(0, int(y) - 1)  # chỉ tính phần có khung, nền giữ nguyên
        c, d = min(width, int(x + wide * zoom) + 2), min(height, int(y + tall * zoom) + 2)
        image[b:d, a:c] = cv2.warpAffine(self.ready, np.float64([[zoom, 0, x - a], [0, zoom, y - b]]), (c - a, d - b), dst=image[b:d, a:c].copy(), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_TRANSPARENT)
        return image


@lru_cache(maxsize=2)
def grid(width: int, height: int) -> tuple[np.ndarray, np.ndarray]:
    columns, rows = np.meshgrid(np.arange(width, dtype=np.float32), np.arange(height, dtype=np.float32))
    return columns, rows


def framings(shots: list[Shot]) -> list[Shot]:
    """Tranh phải giữ lâu thì xen toàn cảnh với cận cảnh cho đỡ đứng hình."""
    out: list = []
    for shot in shots:
        if isinstance(shot, Panel):
            out.append(shot)
            continue
        length = shot.end - shot.start
        with Image.open(shot.path) as opened:
            shape = opened.width / opened.height * shot.size[1] / shot.size[0]
        count = min(6, round(length / 6)) if length >= LONG and min(shape, 1 / shape) >= 0.6 else 1
        wide = shot.faces and (shot.faces[2] - shot.faces[0] > 0.66 or shot.faces[3] - shot.faces[1] > 0.6)  # cận cảnh sẽ cắt mất người
        for n in range(count):
            out.append(Shot(shot.path, shot.size, shot.start + length * n / count, shot.start + length * (n + 1) / count, len(out), shot.effect, n % 2 == 1 and not wide, shot.faces))
    return out


def frame_at(shots: list[Shot], index: int, now: float) -> bytes:
    image = shots[index].frame(now)
    since = now - shots[index].start
    fade = shots[index].fade
    if index and since < fade:
        image = cv2.addWeighted(shots[index - 1].frame(now), 1 - since / fade, image, since / fade, 0)
    return image.tobytes()


def frames(shots: list[Shot], total: int, workers: int):
    """Tính trước nhiều khung cùng lúc, trả về đúng thứ tự. Chỉ giữ trong bộ nhớ những tranh đang cần."""
    waiting: deque = deque()
    with ThreadPoolExecutor(workers) as pool:
        index = 0
        try:
            for n in range(total):
                now = n / FPS
                while index + 1 < len(shots) and now >= shots[index].end:
                    index += 1
                for shot in shots[max(0, index - 1):index + 1]:
                    if shot.ready is None:
                        shot.prepare()
                waiting.append((index, pool.submit(frame_at, shots, index, now)))
                if len(waiting) >= workers * 3:
                    at, job = waiting.popleft()
                    yield job.result()
                    for shot in shots[max(0, at - 3):max(0, at - 1)]:
                        shot.ready = None
            while waiting:
                yield waiting.popleft()[1].result()
        finally:
            pool.shutdown(wait=True, cancel_futures=True)


# --- ghép ---

def timeline(key: str, data: dict) -> tuple[list[dict], float]:
    """Thời điểm của từng cảnh, khớp số khung để tiếng không lệch dần."""
    out, clock = [], 0.0
    for n, scene in enumerate(data["scenes"]):
        path = voice_file(key, data, scene)
        after = data["scenes"][n + 1] if n + 1 < len(data["scenes"]) else None
        pause = CHAPTER_PAUSE if after is None or chapter_of(data, after) != chapter_of(data, scene) else PAUSE
        said = seconds_of(path)
        quote = film.quoted(data, scene["quote"]) if scene.get("quote") else None  # đọc xong thì nghe một câu thoại gốc của phim
        at = round((said + 0.25) * FPS) / FPS
        length = round((at + quote["length"] if quote else said) * FPS + pause * FPS) / FPS
        out.append({"scene": scene, "audio": path, "start": clock, "said": said, "length": length, "words": json.loads(path.with_suffix(".json").read_text(encoding="utf-8")),
                    "quote": {**quote, "at": at} if quote else None})
        clock += length
    return out, clock


def chapter_of(data: dict, scene: dict) -> int:
    """Chương để hiện tên và nghỉ dài. Review thì liền mạch nên không có."""
    return scene["chapter"] or (scene.get("at") or 0 if data.get("manga") and data["mode"] == "full" else 0)


def panels(key: str, data: dict, plan: list[dict], first: Path, size: tuple[int, int]) -> list[Panel]:
    """Các khung truyện theo lời đọc. Cảnh căng thẳng thì cắt thẳng, trong một cảnh thì hòa nhanh, sang chương mới thì hòa chậm."""
    shots: list[Panel] = []
    known = {p["id"]: p for p in data["panels"]}
    chapter = None
    for item in plan:
        scene = item["scene"]
        found = [(n, path) for n in scene.get("panels", []) if (path := comic.path_of(key, data, n))]
        found = thin(found, max(1, int(item["length"] / 1.6))) or [(0, shots[-1].path if shots else first)]
        times = moments(scene["voice"], item["words"], item["length"], [(scene.get("cues") or {}).get(str(n), "") for n, _ in found]) + [item["length"]]
        for n, (number, path) in enumerate(found):
            start, end = item["start"] + times[n], item["start"] + times[n + 1]
            if shots and shots[-1].path == path:
                shots[-1].end = end
                continue
            shot = Panel(path, size, start, end, len(shots), data["direction"] == "rtl", known.get(number, {}).get("bodies"))
            shot.fade = FADE if n == 0 and chapter_of(data, scene) != chapter else 0 if scene.get("mood") == "tense" else 0.2 if n else 0.35
            shots.append(shot)
        chapter = chapter_of(data, scene)
    return soften(shots)


def clips(key: str, data: dict, plan: list[dict], first: Path, size: tuple[int, int]) -> list[film.Clip]:
    """Các đoạn phim theo lời đọc. Đoạn nào cũng ngắn: lời dài hơn hình thì chuyển sang cảnh quay kế tiếp."""
    out: list[film.Clip] = []
    source, info = film.path_of(key, data), data["film"]
    order = [p for p in data["panels"] if not p["skip"]]
    known = {p["id"]: p for p in data["panels"]}
    planned = {n for s in data["scenes"] for n in (*s.get("panels", []), s.get("quote"))}

    def add(panel: dict, start: float, end: float, src: float | None = None) -> None:
        before = out[-1] if out else None
        at = film.begin_at(panel, end - start, before, info["duration"]) if src is None else src
        clip = film.Clip(source, size, start, end, at, panel, comic.path_of(key, data, panel["id"]) or first, info["width"] / info["height"], FPS)
        clip.quote = src is not None
        out.append(clip)

    for item in plan:
        scene, quote = item["scene"], item["quote"]
        room = quote["at"] if quote else item["length"]
        found = [(n, known[n]) for n in scene.get("panels", []) if n in known]
        found = thin(found, max(1, int(room / 1.6))) or [(0, out[-1].panel if out else order[0])]
        times = moments(scene["voice"], item["words"], room, [(scene.get("cues") or {}).get(str(n), "") for n, _ in found]) + [room]
        fresh = len(out)
        for (_, panel), a, b in zip(found, times, times[1:]):
            count = max(1, -int(-(b - a) // film.EXCERPT))
            for n in range(count):  # cắt theo khung hình để không hở
                start, end = (item["start"] + round((a + (b - a) * k / count) * FPS) / FPS for k in (n, n + 1))
                if n:
                    after = [p for p in order if p["id"] > panel["id"] and p["id"] not in planned]
                    panel = after[0] if after else panel
                    planned.add(panel["id"])
                if end > start:
                    add(panel, start, end)
        if fresh and len(out) > fresh and scene.get("mood") != "tense":
            out[fresh].fade = 0.25
        if quote:
            add(known[quote["panel"]], item["start"] + room, item["start"] + item["length"], quote["src"])
    return soften(out)


def music() -> Path | None:
    found = sorted((config.ROOT / "assets" / "music").glob("*.mp3"))
    return random.choice(found) if found and config.get("MUSIC", "1") != "0" else None


def marks_of(key: str, data: dict, plan: list[dict]) -> list[str]:
    """Mốc từng chương, nếu video gồm nhiều chương."""
    titles = {c["number"]: c["title"] for c in project.chapters(key)}
    marks, last = [], 0
    end = plan[-1]["start"] + plan[-1]["length"] if plan else 0
    for item in plan if data["mode"] != "quick" else []:
        chapter = item["scene"]["chapter"] or item["scene"].get("at") or 0
        start = item["start"] if marks else 0  # YouTube đòi mốc đầu ở 0:00, các mốc cách nhau từ 10 giây
        if chapter > last and end - start >= 10 and (not marks or start - marks[-1][0] >= 10):
            marks.append((start, titles.get(chapter, "")))
            last = chapter
    return [f"{_clock(start, '.')[:8]} {title}" for start, title in marks] if len(marks) > 2 else []


def about(key: str, data: dict, plan: list[dict] | None = None) -> str:
    """Mô tả để đăng YouTube. Không có plan thì dùng mốc chương của lần dựng trước."""
    marks = data.get("marks", []) if plan is None else marks_of(key, data, plan)
    post = data.get("post") or {}
    head = [post["titles"][0] if post.get("titles") else project.named(data), "", *([post["intro"], ""] if post.get("intro") else [])]
    return "\n".join([*head, f"{comic.MODES[data['mode']]}. Lời kể và giọng đọc có dùng AI. {'Trích đoạn phim' if data.get('film') else 'Hình ảnh'} thuộc về tác giả và đơn vị phát hành." if data.get("manga") else f"{project.MODES[data['mode']]}. Tranh minh họa và giọng đọc có dùng AI.", *(["", *marks] if marks else []),
                      *(["", " ".join("#" + t for t in post["tags"])] if post.get("tags") else [])]) + "\n"


def describe(key: str) -> None:
    """Ghi lại description.txt sau khi đổi tên hoặc lời giới thiệu."""
    data = project.load(key)
    (project.folder(key) / "description.txt").write_text(about(key, data), encoding="utf-8")


def thumbnail(data: dict, picture: Path, out: Path) -> None:
    size = (1280, 720) if data["shape"] == "wide" else (720, 1280)
    with Image.open(picture) as opened:
        picture = opened.convert("RGB")
    image = ImageOps.fit(picture, size, Image.LANCZOS, centering=(0.5, 0.3))
    if data.get("manga") and picture.width / picture.height < 0.7 * size[0] / size[1]:  # khung cao: giữ trọn trên nền mờ
        image = ImageEnhance.Brightness(image.filter(ImageFilter.GaussianBlur(24))).enhance(0.5)
        front = ImageOps.contain(picture, (size[0], round(size[1] * 0.98)), Image.LANCZOS)
        image.paste(front, ((size[0] - front.width) // 2, 0))
    shade = Image.new("L", (1, size[1]))
    shade.putdata([round(max(0, y / size[1] - 0.45) * 2 * 200) for y in range(size[1])])
    image.paste("black", mask=shade.resize(size).point(lambda v: min(v, 200)))
    path = next((f for f in (config.get("FONT"), *FONTS) if f and os.path.exists(f)), None)
    if path:
        draw, letter = ImageDraw.Draw(image), size[0] // 13
        while True:
            face, lines = ImageFont.truetype(path, letter), [""]
            for word in project.named(data).split():
                longer = f"{lines[-1]} {word}".strip()
                if draw.textlength(longer, font=face) <= size[0] * 0.9:
                    lines[-1] = longer
                else:
                    lines.append(word)
            if len(lines) <= 3 or letter < 30:
                break
            letter = round(letter * 0.85)
        y = size[1] * 0.94 - len(lines) * letter * 1.2
        for line in lines:
            draw.text((size[0] / 2, y), line, font=face, fill="white", anchor="ma", stroke_width=max(2, letter // 14), stroke_fill="black")
            y += letter * 1.2
    image.save(out, "JPEG", quality=92)


def ready(key: str) -> None:
    """Những thứ phải có trước khi dựng: giọng đọc, không khí nhạc, vị trí khuôn mặt."""
    speak(key)
    story.feel(key)
    images.aim(key)
    publish.ensure(key)


def pan(shots: list, picture: Path, size: tuple[int, int], item: dict, faces: list | None) -> Shot | Panel:
    """Tranh ngang trong khung dọc: lia ngang trên nền mờ thay vì thu nhỏ đứng yên."""
    start, end = item["start"], item["start"] + item["length"]
    with Image.open(picture) as opened:
        lying = opened.width > opened.height
    if lying and size[1] > size[0]:
        return Panel(picture, size, start, end, len(shots), len(shots) % 2 == 1, [faces] if faces else None)
    return Shot(picture, size, start, end, len(shots), item["scene"].get("effect", ""), faces=faces)


def render(key: str, clip: list[dict] | None = None, title: str = "", out: str = "video.mp4") -> Path:
    """clip: chỉ dựng các cảnh này thành video dọc, không kèm phụ đề rời, mô tả và ảnh bìa."""
    if not clip:
        ready(key)
    data, base = project.load(key), project.folder(key)
    if clip:
        data.update(scenes=clip, shape="tall")
    if not data["scenes"]:
        raise RuntimeError("Chưa có cảnh nào")
    pictures = [project.picture_of(key, s) for s in data["scenes"]]
    if not any(pictures):
        raise RuntimeError("Chưa có tranh nào. Hãy vẽ tranh, đưa ảnh vào, hoặc chọn tranh gốc cho các cảnh")
    log.info("Đang ghép tiếng")
    size = project.SIZES[data["shape"]]
    plan, total = timeline(key, data)
    first = next(p for p in pictures if p)
    movie = data.get("film")
    shots: list = clips(key, data, plan, first, size) if movie else panels(key, data, plan, first, size) if data.get("manga") else []
    for item, picture in zip([] if data.get("manga") else plan, pictures):
        picture = picture or (shots[-1].path if shots else first)  # cảnh thiếu tranh thì giữ tranh trước
        aim = item["scene"].get("aim") or {}
        if shots and shots[-1].path == picture:
            shots[-1].end = item["start"] + item["length"]
        else:
            shots.append(pan(shots, picture, size, item, aim["faces"] if aim.get("of") == picture.name else None))
    shots = shots if data.get("manga") else soften(framings(shots))
    lines, shown, titles, named = [], [], [], {c["number"]: c["title"] for c in project.chapters(key)}
    room = 26 if data["shape"] == "tall" else 64
    room = room // 2 if re.search(r"[\u3040-\u30ff\u3400-\u9fff]", data["scenes"][0]["voice"]) else room
    glowing = config.get("SUBTITLE_WORDS", "shorts") in (("shorts", "all") if clip else ("all",))
    last = None
    for item in plan:
        pieces = captions(item["scene"]["voice"], item["words"], item["said"] + 0.15, room)
        lines += [(t, round(a + item["start"], 3), round(b + item["start"], 3)) for t, a, b in pieces]
        shown += [(t, round(a + item["start"], 3), round(b + item["start"], 3), *mark) for t, a, b, *mark in (lit(item["scene"]["voice"], item["words"], pieces) if glowing else pieces)]
        if quote := item["quote"]:
            begin, step = item["start"] + quote["at"], quote["length"]
            said = [(t, round(a + begin, 3), round(b + begin, 3)) for t, a, b in captions(quote["text"], [], step, room)] if quote["text"] else []
            lines += said
            shown += said
        if (chapter := chapter_of(data, item["scene"])) and chapter != last:
            last = chapter
            titles.append((named.get(last, ""), item["start"] + 0.2, item["start"] + min(4, item["length"])))
    work = base / "work"
    work.mkdir(exist_ok=True)
    if not clip:
        (base / "video.srt").write_text(srt(lines), encoding="utf-8")
        (base / "description.txt").write_text(about(key, data, plan), encoding="utf-8")
    (work / "text.ass").write_text(ass(shown if config.get("SUBTITLES", "1") != "0" else [], titles, size, bool(data.get("manga")) and not movie, (title, total) if title else None), encoding="utf-8")

    wrong: dict[int, str] = {}

    def sound(item):
        out = work / f"{item['scene']['id']}.wav"
        ffmpeg("-i", item["audio"], "-af", f"apad=whole_dur={item['length']:.5f}", "-t", f"{item['length']:.5f}", "-ar", "48000", "-ac", "1", out)
        wrong[item["scene"]["id"]] = faults.voice(out, item["said"])
        if item["quote"]:
            film.quote_sound(film.path_of(key, data), item["quote"], out)

    stop.each(sound, plan, 4)
    (work / "sounds.txt").write_text("".join(f"file '{i['scene']['id']}.wav'\n" for i in plan), encoding="utf-8")
    ffmpeg("-f", "concat", "-safe", "0", "-i", work / "sounds.txt", "-c", "copy", work / "voice.wav")
    song, partial = music(), work / "video.mp4"
    own = config.get("MUSIC", "1") != "0" and not song
    nature = config.get("NATURE_SOUNDS", "1") != "0" and any(i["scene"].get("effect") in soundscape.NOISES for i in plan)
    layers = []  # (nguồn, độ to)
    if movie and movie["audio"] and (loud := film.loudness()):
        log.info("Đang lấy tiếng gốc của các đoạn phim")
        film.soundtrack(film.path_of(key, data), shots, work, work / "film.wav")
        layers.append((["-i", "film.wav"], loud))
    if song:
        layers.append((["-stream_loop", "-1", "-i", str(song.resolve())], 0.22))
    if own or nature:
        log.info("Đang tạo nhạc nền")
        soundscape.bed(work / "bed.wav", [{"start": i["start"], "length": i["length"], "mood": i["scene"].get("mood"), "effect": i["scene"].get("effect")} for i in plan], total, own, nature)
        layers.append((["-i", "bed.wav"], 0.3))
    inputs = ["-i", "voice.wav", *(x for source, _ in layers for x in source)]
    level = "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000"
    graph = f"[0:v]ass=text.ass[v];[1:a]{level}[a]" if not layers else \
        ("[0:v]ass=text.ass[v];[1:a]asplit[say][key];"
         + "".join(f"[{n}:a]volume={loud},aresample=48000,aformat=channel_layouts=mono[l{n}];" for n, (_, loud) in enumerate(layers, 2))
         + "".join(f"[l{n}]" for n in range(2, 2 + len(layers))) + f"amix=inputs={len(layers)}:duration=longest:normalize=0[bed];"
         f"[bed][key]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[low];[say][low]amix=inputs=2:duration=first:normalize=0,{level}[a]")
    process = subprocess.Popen(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1]}", "-r", str(FPS), "-i", "-",
         *inputs, "-filter_complex", graph, "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "160k", "-t", f"{total:.3f}", "-movflags", "+faststart", "video.mp4"],
        cwd=work, stdin=subprocess.PIPE, stderr=(work / "ffmpeg.log").open("wb"), creationflags=QUIET)
    count = round(total * FPS)
    try:
        for n, frame in enumerate(frames(shots, count, max(2, min(6, (os.cpu_count() or 4) - 2)))):
            if n % FPS == 0:
                stop.check()
            if n % max(1, count // 20) == 0:
                log.info("Đang dựng hình %s%%", round(100 * n / count))
            process.stdin.write(frame)
        process.stdin.close()
        failed = process.wait()
    except (BrokenPipeError, OSError):
        failed = process.wait() or 1
    except BaseException:
        process.kill()
        process.wait()
        raise
    finally:
        for shot in shots:
            shot.ready = None  # đoạn phim còn giữ tiến trình giải mã
    if failed:
        raise RuntimeError("ffmpeg dựng video lỗi: " + (work / "ffmpeg.log").read_text(encoding="utf-8", errors="replace")[-300:])
    partial.replace(base / out)
    if not clip:
        project.edit(key, lambda p: p.update(marks=marks_of(key, data, plan)))
        examine(key, data, base / out, plan, total, wrong)
        cover(key, data, pictures, base / "thumbnail.jpg")
    for leftover in work.iterdir():
        try:
            leftover.unlink()
        except OSError:  # Windows còn giữ file nhật ký
            pass
    return base / out


def examine(key: str, data: dict, video: Path, plan: list[dict], total: float, wrong: dict[int, str]) -> None:
    """Soi lại video đã dựng và ghi chỗ đáng ngờ kèm thời điểm. Không chặn: người dùng quyết định."""
    log.info("Đang kiểm tra video")
    pace = faults.pace([(i["scene"]["id"], i["scene"]["voice"], i["said"]) for i in plan])
    found = [(i["start"], i["scene"]["id"], why) for i in plan for why in (wrong.get(i["scene"]["id"]), pace.get(i["scene"]["id"])) if why]
    try:
        seen = ffmpeg("-i", video, "-an", "-vf", "fps=5,scale=320:-2,blackdetect=d=1.5:pix_th=0.06,freezedetect=n=0.0003:d=6", "-f", "null", "-")
        at = lambda t: next((i["scene"]["id"] for i in reversed(plan) if i["start"] <= t + 0.05), plan[0]["scene"]["id"])
        found += [(t, at(t), why) for t, why in faults.picture(seen, total)]
    except RuntimeError as error:
        log.warning("Chưa soi được hình của video: %s", error)
    project.edit(key, lambda p: p.update(faults=[{"at": round(t, 1), "scene": n, "what": why} for t, n, why in sorted(found)][:30]))


def cover(key: str, data: dict, pictures: list, out: Path) -> None:
    """Ảnh bìa từ tranh AI chấm hợp nhất."""
    best = max((n for n, p in enumerate(pictures) if p), key=lambda n: ((data["scenes"][n].get("aim") or {}).get("cover", 0), -n))
    chosen = pictures[best]
    if data.get("manga"):
        shown = {n for s in data["scenes"] for n in s.get("panels", [])}
        ranked = sorted((p for p in data["panels"] if p["id"] in shown), key=lambda p: -p["cover"] - ((p["box"][2] - p["box"][0]) > (p["box"][3] - p["box"][1])))
        chosen = next((c for c in (comic.path_of(key, data, p["id"]) for p in ranked) if c), chosen)
    thumbnail(data, chosen, out)
