"""Ước lượng gần xa của một tranh (Depth Anything V2 Small, Apache-2.0) để tiền cảnh trôi khác hậu cảnh. Chạy trên CPU."""

import hashlib
import logging
import threading
from pathlib import Path

import cv2
import httpx
import numpy as np

from . import config, stop

log = logging.getLogger("novelreel.depth")
URL = "https://huggingface.co/onnx-community/depth-anything-v2-small/resolve/4472b7362082ad9968fee890ca0f1e5aca36b93d/onnx/model.onnx"
SHA256 = "afb6a5c28f3b6bf1618c6e43f02073ef9dfdc70e937502d51603e57b0a1df10c"
LOCK = threading.Lock()
STATE = {"model": None, "broken": False}


def _download() -> Path:
    path = config.data_dir() / "models" / "depth-anything-v2-small.onnx"
    if path.exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    partial, digest = path.with_suffix(".part"), hashlib.sha256()
    with httpx.stream("GET", URL, follow_redirects=True, timeout=60) as reply, partial.open("wb") as out:
        reply.raise_for_status()
        size, done = int(reply.headers.get("content-length", 0)), 0
        for chunk in reply.iter_bytes(1 << 20):
            stop.check()
            out.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            log.info("Đang tải model chiều sâu (chỉ lần đầu) %s%%", round(100 * done / size) if size else "")
    if digest.hexdigest() != SHA256:
        partial.unlink()
        raise RuntimeError("file model tải về không đúng")
    partial.replace(path)
    return path


def _infer(picture: np.ndarray) -> np.ndarray:
    if STATE["model"] is None:
        import openvino

        STATE["model"] = openvino.Core().compile_model(str(_download()), "CPU")
    height, width = picture.shape[:2]
    scale = 518 / max(height, width)
    size = (max(14, round(width * scale / 14) * 14), max(14, round(height * scale / 14) * 14))
    small = cv2.resize(picture, size, interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    small = (small - np.float32([0.485, 0.456, 0.406])) / np.float32([0.229, 0.224, 0.225])
    return np.asarray(STATE["model"](small.transpose(2, 0, 1)[None])[0]).squeeze()


def near(path: Path) -> np.ndarray | None:
    """Bản đồ 0 (xa) tới 1 (gần), cỡ nhỏ. None nếu tắt hoặc máy không chạy được: khi đó tranh chuyển động phẳng."""
    if config.get("DEPTH", "1") == "0" or STATE["broken"]:
        return None
    try:
        data = path.read_bytes()
        saved = config.data_dir() / "depth" / (hashlib.sha256(data).hexdigest()[:24] + ".png")
        with LOCK:
            if saved.exists() and (kept := cv2.imdecode(np.frombuffer(saved.read_bytes(), np.uint8), cv2.IMREAD_GRAYSCALE)) is not None:
                return kept.astype(np.float32) / 255
            depth = _infer(cv2.cvtColor(cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB))
        low, high = np.percentile(depth, (2, 98))
        depth = np.clip((depth - low) / max(1e-6, high - low), 0, 1).astype(np.float32)
        # Nới tiền cảnh ra một chút rồi làm mờ, để mép nhân vật không bị xé khi dịch chuyển.
        depth = cv2.GaussianBlur(cv2.dilate(depth, np.ones((7, 7), np.uint8)), (0, 0), 5)
        saved.parent.mkdir(exist_ok=True)
        saved.write_bytes(cv2.imencode(".png", (depth * 255).astype(np.uint8))[1].tobytes())
        return depth
    except Exception as error:
        STATE["broken"] = True
        log.warning("Không tính được chiều sâu (%s), tranh sẽ chuyển động phẳng", type(error).__name__)
        return None


def subject(depth: np.ndarray | None) -> tuple[float, float]:
    """Tâm khung cận cảnh (0-1): phần trên của vùng gần nhất, thường là mặt nhân vật."""
    if depth is None:
        return 0.5, 0.4
    ys, xs = np.nonzero(depth >= max(0.6, float(np.percentile(depth, 75))))
    if len(xs) < 20:
        return 0.5, 0.4
    top = ys <= np.percentile(ys, 40)
    return float(np.median(xs[top])) / depth.shape[1], float(np.percentile(ys, 25)) / depth.shape[0]
