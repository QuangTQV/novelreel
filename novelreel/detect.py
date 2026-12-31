"""Nhận diện khung truyện, chữ, người và bóng thoại bằng hai model nhỏ chạy trên CPU. Tắt hoặc lỗi thì comic.py tự cắt theo rãnh.

Khung, chữ, người: forkger/manga-panel-rfdetr (Apache-2.0, huấn luyện trên Manga109-s). Bóng thoại: ogkalu/comic-text-and-bubble-detector v4-s (Apache-2.0). Xem NOTICE."""

import hashlib
import logging
import threading
from pathlib import Path

import httpx
import numpy as np
from PIL import Image

from . import config, stop

log = logging.getLogger("novelreel.detect")
MODELS = {
    "panel": ("https://huggingface.co/forkger/manga-panel-rfdetr/resolve/4affe8220ac7869e8b0ae9469364147ab9e7d7a5/manga-panel-rfdetr-med-576.onnx",
              "38d42cd9717359914aa40376ec554c7741e4abf37c989ce8a16e6c7c9bc37a29", 121),
    "bubble": ("https://huggingface.co/ogkalu/comic-text-and-bubble-detector/resolve/16e8a622f91fabc6b5b65c96d32d1183f8843546/detector-v4-s_int8.onnx",
               "5fe9e4f576e49d4e7e8b0e029d6d3cdc252abd4694113e1cae120e62c931ea79", 11),
}
SURE = {1: 0.4, 2: 0.5, 3: 0.5}  # khung, chữ, người
LOCK = threading.Lock()  # OpenVINO đã dùng hết nhân CPU, chạy hai lượt cùng lúc chỉ chậm hơn
READY: dict = {}
BROKEN: set = set()


def fetch(path: Path, url: str, sha256: str, what: str) -> Path:
    """Tải một lần, đúng mã băm mới dùng."""
    if path.exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    partial, digest = path.with_suffix(".part"), hashlib.sha256()
    with httpx.stream("GET", url, follow_redirects=True, timeout=60) as reply, partial.open("wb") as out:
        reply.raise_for_status()
        size, done = int(reply.headers.get("content-length", 0)), 0
        for chunk in reply.iter_bytes(1 << 20):
            stop.check()
            out.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            log.info("Đang tải %s (chỉ lần đầu) %s%%", what, round(100 * done / size) if size else "")
    if digest.hexdigest() != sha256:
        partial.unlink()
        raise RuntimeError("file model tải về không đúng")
    partial.replace(path)
    return path


def _model(name: str):
    if name not in READY:
        import openvino

        url, sha256, _ = MODELS[name]
        core = openvino.Core()
        model = core.read_model(str(fetch(config.data_dir() / "models" / url.rsplit("/", 1)[1], url, sha256, "model tách khung truyện")))
        if name == "bubble":  # cố định cỡ ảnh thì chạy nhanh hơn
            model.reshape({"images": [1, 3, 640, 640], "orig_target_sizes": [1, 2]})
        READY[name] = core.compile_model(model, "CPU")
    return READY[name]


def _run(name: str, work):
    if config.get("PANEL_MODEL", "1") == "0" or name in BROKEN:
        return None
    try:
        with LOCK:
            return work(_model(name))
    except stop.Stopped:
        raise
    except Exception as error:
        BROKEN.add(name)
        log.warning("Không chạy được model nhận diện khung (%s), sẽ cắt theo rãnh trắng", type(error).__name__)
        return None


def page(picture: Image.Image) -> dict | None:
    """{panels: [(khung, độ chắc)], texts: [khung], bodies: [khung]} theo điểm ảnh. None nếu không chạy được."""
    width, height = picture.size
    small = np.asarray(picture.convert("RGB").resize((576, 576), Image.BILINEAR), np.float32) / 255
    small = (small - np.float32([0.485, 0.456, 0.406])) / np.float32([0.229, 0.224, 0.225])

    def work(model):
        found = [np.asarray(v)[0] for v in model({"input": small.transpose(2, 0, 1)[None]}).values()]
        places, scores = next(v for v in found if v.shape[-1] == 4), next(v for v in found if v.shape[-1] != 4)
        return places, 1 / (1 + np.exp(-scores))

    got = _run("panel", work)
    if got is None:
        return None
    out: dict = {"panels": [], "texts": [], "bodies": []}
    for kind, name in ((1, "panels"), (2, "texts"), (3, "bodies")):
        for i in np.flatnonzero(got[1][:, kind] >= SURE[kind]):
            x, y, w, h = (float(v) for v in got[0][i])
            box = tuple(int(round(min(1, max(0, v)) * side)) for v, side in ((x - w / 2, width), (y - h / 2, height), (x + w / 2, width), (y + h / 2, height)))
            if box[2] - box[0] > 4 and box[3] - box[1] > 4:
                out[name].append((box, float(got[1][i][kind])) if name == "panels" else box)
    return out


def bubbles(strip: Image.Image) -> list[tuple[int, int]] | None:
    """Các khoảng hàng có bóng thoại hoặc chữ trong một dải webtoon, để không cắt ngang."""
    width, height = strip.size
    step, out = round(width * 1.5), []
    for top in range(0, height, step):
        stop.check()
        view = strip.crop((0, top, width, min(height, top + step)))
        small = np.asarray(view.convert("RGB").resize((640, 640), Image.BOX), np.float32).transpose(2, 0, 1)[None] / 255
        got = _run("bubble", lambda model: [np.asarray(model({"images": small, "orig_target_sizes": np.array([view.size], np.int64)})[o]) for o in model.outputs])
        if got is None:
            return None
        _, places, scores = got
        out += [(top + int(b[1]), top + int(b[3])) for b, sure in zip(places[0], scores[0]) if sure >= 0.3]
    return out
