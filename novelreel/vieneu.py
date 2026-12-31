"""Cài và tự mở máy chủ giọng VieNeu-TTS trong môi trường riêng, để không lẫn thư viện với NovelReel."""

import atexit
import hashlib
import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from . import config, stop

log = logging.getLogger("novelreel.vieneu")
SERVER = ("https://raw.githubusercontent.com/pnnbao97/VieNeu-TTS/63aead5/apps/openai_speech.py", "78d177d1525d4a67535ecf29bf0ee2f30b6a86ee2aceaa1e70539539e9a13ef6")
PACKAGES = ("vieneu==3.9.2", "fastapi", "uvicorn", "python-multipart")
OLDER = "onnxruntime==1.20.1"  # bản mới làm tắt chương trình trên Windows có Visual C++ runtime cũ
QUIET = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LOCK = threading.Lock()
RUNNING: list[subprocess.Popen] = []


def home() -> Path:
    return config.data_dir() / "vieneu"


def python() -> Path:
    return home() / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def ready() -> bool:
    return python().exists() and (home() / "openai_speech.py").exists() and (home() / "installed").exists()


def _run(*args) -> bool:
    done = stop.run([str(a) for a in args], cwd=home(), text=True, encoding="utf-8", errors="replace")
    if done.returncode:
        log.warning("%s", (done.stderr or "").strip()[-400:])
    return done.returncode == 0


def install() -> None:
    """Tải khoảng 300 MB thư viện; model giọng tải thêm ở lần mở đầu tiên."""
    if ready():
        return
    home().mkdir(parents=True, exist_ok=True)
    log.info("Đang tải máy chủ giọng VieNeu")
    code = httpx.get(SERVER[0], timeout=60, follow_redirects=True).raise_for_status().content
    if hashlib.sha256(code).hexdigest() != SERVER[1]:
        raise RuntimeError("File máy chủ VieNeu tải về không khớp bản đã kiểm tra")
    (home() / "openai_speech.py").write_bytes(code)
    log.info("Đang cài thư viện giọng VieNeu, mất vài phút")
    if not python().exists() and not _run(sys.executable, "-m", "venv", home() / "venv"):
        raise RuntimeError("Không tạo được môi trường riêng cho VieNeu")
    if not _run(python(), "-m", "pip", "install", "-q", "--disable-pip-version-check", *PACKAGES):
        raise RuntimeError("Không cài được thư viện VieNeu, hãy kiểm tra mạng rồi thử lại")
    if not _run(python(), "-c", "import onnxruntime"):
        log.info("Đổi sang bản onnxruntime hợp với máy này")
        if not _run(python(), "-m", "pip", "install", "-q", "--disable-pip-version-check", "--no-deps", OLDER) or not _run(python(), "-c", "import onnxruntime"):
            raise RuntimeError("onnxruntime không chạy được trên máy này. Hãy cập nhật Microsoft Visual C++ Redistributable rồi thử lại")
    (home() / "installed").write_text("vieneu 3.9.2", encoding="utf-8")


def _answers(url: str) -> bool:
    try:
        return httpx.get(f"{url}/voices", timeout=3).status_code == 200
    except httpx.HTTPError:
        return False


def ensure(url: str) -> None:
    """Máy chủ chưa mở mà đã cài thì mở. Địa chỉ ở máy khác thì không đụng tới."""
    place = urlsplit(url)
    with LOCK:
        if _answers(url) or place.hostname not in ("127.0.0.1", "localhost") or not ready():
            return
        close()
        log.info("Đang mở giọng VieNeu")
        with (home() / "server.log").open("wb") as output:
            RUNNING.append(subprocess.Popen([str(python()), "openai_speech.py"], cwd=home(), stdout=output, stderr=output, creationflags=QUIET,
                                            env={**os.environ, "VIENEU_BACKEND": "onnx", "VIENEU_PRECISION": "int8", "HOST": "127.0.0.1", "PORT": str(place.port or 8000), "PYTHONUTF8": "1"}))
        limit = time.time() + 600  # lần đầu phải tải model
        while time.time() < limit:
            stop.check()
            if RUNNING[-1].poll() is not None:
                RUNNING.clear()
                raise RuntimeError(f"Giọng VieNeu không mở được, xem {home() / 'server.log'}")
            if _answers(url):
                return
            time.sleep(1)
        close()
        raise RuntimeError("Giọng VieNeu mở quá lâu, hãy thử lại")


def close() -> None:
    """Tắt máy chủ do chính NovelReel mở, trả lại bộ nhớ."""
    while RUNNING:
        process = RUNNING.pop()
        if process.poll() is None:
            if os.name == "nt":  # python của venv chỉ là vỏ, phải tắt cả tiến trình con
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, creationflags=QUIET)
            else:
                process.terminate()
            try:
                process.wait(10)
            except subprocess.TimeoutExpired:
                process.kill()


atexit.register(close)
