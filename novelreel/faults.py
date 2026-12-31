"""Tự kiểm tra video vừa dựng: giọng đọc mất chữ, ngắt quãng, hình đen, hình đứng, sai độ dài."""

import re
import statistics
import wave
from pathlib import Path

import numpy as np

STEP = 0.02
GAP = 2.0  # giọng đọc im giữa câu lâu hơn chừng này giây là bất thường


def voice(path: Path, said: float) -> str:
    """Lỗi nghe được trong một cảnh, chỉ xét phần giọng đọc."""
    with wave.open(str(path), "rb") as handle:
        rate = handle.getframerate()
        sound = np.frombuffer(handle.readframes(round(said * rate)), np.int16).astype(np.float32) / 32768
    block = round(rate * STEP)
    if len(sound) < block:
        return "không có giọng đọc"
    power = np.sqrt((sound[:len(sound) // block * block].reshape(-1, block) ** 2).mean(axis=1))
    loud = np.flatnonzero(power > 0.004)  # khoảng -48 dB
    if len(loud) * STEP < 0.2:
        return "gần như không nghe thấy giọng đọc"
    gap = float(np.diff(loud).max(initial=0)) * STEP
    return f"giọng đọc im {gap:.1f} giây giữa câu" if gap >= GAP else ""


def pace(spoken: list[tuple[int, str, float]]) -> dict[int, str]:
    """Cảnh đọc nhanh hoặc chậm khác hẳn cả video: thường là máy đọc bỏ chữ hoặc lặp chữ. spoken: [(số cảnh, lời, số giây)]."""
    speeds = {n: len(text) / seconds for n, text, seconds in spoken if len(text) >= 40 and seconds > 0}
    if len(speeds) < 5:
        return {}
    usual = statistics.median(speeds.values())
    return {n: "đọc nhanh bất thường, có thể bị mất chữ" if v > usual * 1.7 else "đọc chậm bất thường, có thể bị lặp chữ" for n, v in speeds.items() if v > usual * 1.7 or v < usual / 1.8}


def picture(log: str, total: float) -> list[tuple[float, str]]:
    """[(giây, lỗi)] từ nhật ký blackdetect, freezedetect của ffmpeg."""
    out = [(float(a), f"hình đen {float(d):.1f} giây") for a, d in re.findall(r"black_start:([\d.]+).*?black_duration:([\d.]+)", log)]
    starts, lengths = re.findall(r"freeze_start: ([\d.]+)", log), re.findall(r"freeze_duration: ([\d.]+)", log)
    for n, a in enumerate(starts):
        out.append((float(a), f"hình đứng yên {float(lengths[n]) if n < len(lengths) else total - float(a):.1f} giây"))
    times = re.findall(r"time=(\d+):(\d+):([\d.]+)", log)
    if times:
        h, m, s = times[-1]
        real = int(h) * 3600 + int(m) * 60 + float(s)
        if abs(real - total) > 1:
            out.append((min(real, total), f"video dài {real:.0f} giây, đúng ra là {total:.0f} giây"))
    return sorted(out)
