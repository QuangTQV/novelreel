"""Nghe lời thoại khi phim không có phụ đề: faster-whisper chạy trong môi trường riêng, cài ở lần dùng đầu tiên."""

import json
import logging
import os
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg

from . import config, stop

log = logging.getLogger("novelreel.hearing")
PACKAGES = ("faster-whisper==1.2.1", "ctranslate2==4.6.0", "onnxruntime==1.20.1", "setuptools<81") if os.name == "nt" else ("faster-whisper==1.2.1",)  # bản mới hơn tắt đột ngột trên một số máy Windows
MODEL = "large-v3-turbo"
LONGEST, SILENCE = 1.2, 0.8  # giây: một từ dài nhất, khoảng lặng thì sang câu mới
WORKER = '''import json, sys, wave
import numpy
from faster_whisper import WhisperModel
model = WhisperModel(sys.argv[2], device="cpu", compute_type="int8")
with wave.open(sys.argv[1], "rb") as handle:  # không dùng bộ giải mã đi kèm, hay lệch phiên bản
    sound = numpy.frombuffer(handle.readframes(handle.getnframes()), numpy.int16).astype(numpy.float32) / 32768
found, about = model.transcribe(sound, vad_filter=True, beam_size=5, condition_on_previous_text=False, word_timestamps=True)
for s in found:
    if s.no_speech_prob < 0.8 and s.avg_logprob > -1.1:
        print(json.dumps([[round(w.start, 3), round(w.end, 3), w.word] for w in s.words]), flush=True)
'''


def home() -> Path:
    return config.data_dir() / "hearing"


def python() -> Path:
    return home() / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def install() -> None:
    if (home() / "installed").exists() and python().exists():
        return
    home().mkdir(parents=True, exist_ok=True)
    log.info("Phim không có phụ đề. Đang cài máy nghe lời thoại, chỉ một lần, mất vài phút")
    for args in ((sys.executable, "-m", "venv", home() / "venv"), (python(), "-m", "pip", "install", "-q", "--disable-pip-version-check", *PACKAGES), (python(), "-c", "import faster_whisper")):
        done = stop.run([str(a) for a in args], cwd=home(), text=True, encoding="utf-8", errors="replace")
        if done.returncode:
            log.warning("%s", (done.stderr or "").strip()[-400:])
            raise RuntimeError("Không cài được máy nghe lời thoại. Hãy kiểm tra mạng, hoặc đưa file phụ đề .srt vào dự án")
    (home() / "installed").write_text(" ".join(PACKAGES), encoding="utf-8")


def phrases(words: list[list]) -> list[list]:
    """Ghép từ thành câu, tách ở khoảng lặng. Whisper hay kéo mốc giờ của một câu qua cả đoạn không ai nói, làm lời thoại dính sang cảnh khác."""
    out: list[list] = []
    for n, (a, b, text) in enumerate(words):
        if b - a > LONGEST:  # từ đầu câu bị kéo về trước, các từ sau bị kéo về sau
            a, b = (b - LONGEST, b) if not n else (a, a + LONGEST)
        ended = out and (a - out[-1][1] > SILENCE or (out[-1][2].rstrip().endswith((".", "?", "!", "。", "？", "！")) and out[-1][1] - out[-1][0] > 1.5))
        if not out or ended:
            out.append([a, b, text])
        else:
            out[-1][1:] = [b, out[-1][2] + text]
    return [[round(a, 3), round(b, 3), text.strip()] for a, b, text in out if text.strip()]


def listen(film: Path, work: Path, seconds: float) -> list[list]:
    """[[bắt đầu, kết thúc, lời]]"""
    install()
    sound = work / "hearing.wav"
    done = stop.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(film), "-vn", "-map", "0:a:0", "-ac", "1", "-ar", "16000", str(sound)])
    if done.returncode:
        raise RuntimeError("Không tách được tiếng của phim")
    log.info("Đang nghe lời thoại. Lần đầu phải tải model 1,6 GB")
    out: list[list] = []
    process = None
    try:
        with (home() / "hearing.log").open("wb") as errors:
            process = subprocess.Popen([str(python()), "-c", WORKER, str(sound), config.get("HEARING_MODEL", MODEL)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors,
                                       text=True, encoding="utf-8", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env={**os.environ, "PYTHONUTF8": "1"})
        for line in process.stdout:
            stop.check()
            if words := json.loads(line):
                out += phrases(words)
                log.info("Đang nghe lời thoại %s%%", min(99, round(100 * words[-1][1] / seconds)))
        if process.wait():
            raise RuntimeError(f"Máy nghe lời thoại bị lỗi, xem {home() / 'hearing.log'}. Bạn có thể đưa file phụ đề .srt vào dự án")
    finally:
        if process and process.poll() is None:
            if os.name == "nt":  # python của venv chỉ là vỏ
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
            process.kill()
        sound.unlink(missing_ok=True)
    return out
