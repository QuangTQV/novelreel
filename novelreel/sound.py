"""Nhạc nền và tiếng mưa, gió, lửa tự tổng hợp, nên không vướng bản quyền. Tính từng đoạn ngắn để video dài không tốn RAM."""

import wave
from pathlib import Path

import numpy as np

from . import stop

RATE = 24000
BLOCK = 8  # giây mỗi lần tính
CHORD = 6.0  # giây mỗi hợp âm
TAIL = 3.0  # hợp âm ngân thêm, chồng lên hợp âm sau

# Hợp âm theo số nốt MIDI: mỗi tâm trạng một vòng bốn hợp âm.
MOODS = {
    "calm": ((48, 55, 60, 64), (45, 52, 57, 60), (41, 48, 57, 60), (43, 50, 59, 62)),
    "wonder": ((50, 57, 62, 66), (47, 54, 62, 66), (43, 50, 59, 62), (45, 52, 61, 64)),
    "warm": ((41, 48, 57, 60), (43, 50, 59, 62), (40, 47, 55, 59), (45, 52, 57, 60)),
    "sad": ((45, 52, 57, 60), (41, 48, 57, 60), (48, 55, 60, 64), (40, 47, 55, 59)),
    "tense": ((38, 45, 50, 53), (38, 46, 50, 53), (36, 43, 51, 55), (37, 45, 49, 52)),
}
NOISES = {"rain": "rain", "snow": "wind", "embers": "fire"}


def _hz(note: float) -> float:
    return 440.0 * 2 ** ((note - 69) / 12)


def _pad(t: np.ndarray, number: int, mood: str) -> np.ndarray:
    """Một hợp âm ngân, t tính từ lúc hợp âm bắt đầu; kèm vài nốt thưa như hộp nhạc."""
    chord, out = MOODS[mood][number % 4], np.zeros_like(t)
    shape = np.clip(t / 2.2, 0, 1) * np.clip((CHORD + TAIL - t) / TAIL, 0, 1)
    shape = shape * shape * (3 - 2 * shape)
    for n, note in enumerate(chord):
        f = _hz(note)
        for detune, loud in ((0.9985, 0.5), (1.0015, 0.5)):
            out += loud * np.sin(2 * np.pi * f * detune * t + n)
        out += 0.22 * np.sin(4 * np.pi * f * t) + 0.07 * np.sin(6 * np.pi * f * t)
    out *= shape * 0.16
    chance = np.random.default_rng(100 + number)
    for beat in range(0 if mood == "tense" else 4):
        if chance.random() < 0.55:
            since = t - beat * CHORD / 4
            f = _hz(chord[int(chance.integers(1, 4))] + 12)
            ring = np.where(since > 0, np.exp(-np.clip(since, 0, None) * 2.2) * np.clip(since / 0.008, 0, 1), 0)
            out += 0.13 * ring * (np.sin(2 * np.pi * f * since) + 0.25 * np.sin(4 * np.pi * f * since))
    return out


def _noise(kind: str, start: int, count: int) -> np.ndarray:
    """Tiếng nền; lọc trong miền tần số, mỗi khối trùm thêm hai đầu rồi cắt để không lộ chỗ nối."""
    size, out = RATE * 2, np.zeros(count)
    hop = size // 2
    bins = np.fft.rfftfreq(size, 1 / RATE)
    color = {"rain": 1 / (1 + (400 / np.maximum(bins, 1)) ** 2) / (1 + (bins / 6000) ** 2), "wind": 1 / (1 + (bins / 260) ** 2) * (bins > 40),
             "fire": 1 / (1 + (bins / 500) ** 2) * (bins > 50)}[kind]
    fade = np.sin(np.pi * (np.arange(size) + 0.5) / size)
    for n in range(start // hop - 1, (start + count) // hop + 1):
        chance = np.random.default_rng([11, n + 10])
        piece = np.fft.irfft(np.fft.rfft(chance.standard_normal(size)) * color, size)
        piece *= 1 / (np.std(piece) + 1e-9)
        if kind == "wind":
            piece *= 0.6 + 0.4 * chance.random()
        if kind == "fire":
            for at in chance.integers(0, size - 300, 7):  # tiếng nổ lách tách
                piece[at:at + 240] += chance.standard_normal(240) * np.exp(-np.arange(240) / 45) * 5
        a, b = max(0, n * hop - start), min(count, n * hop + size - start)
        if b > a:
            out[a:b] += (piece * fade)[a - (n * hop - start):b - (n * hop - start)]
    return out * {"rain": 0.05, "wind": 0.07, "fire": 0.035}[kind]


def bed(path: Path, scenes: list[dict], total: float, music: bool = True, nature: bool = True) -> None:
    """Ghi nhạc nền cả video. scenes: [{start, length, mood, effect}]."""
    def at(second: float) -> dict:
        return next((s for s in reversed(scenes) if s["start"] <= second), scenes[0])

    count = round(total * RATE)
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(RATE)
        for start in range(0, count, BLOCK * RATE):
            stop.check()
            size = min(BLOCK * RATE, count - start)
            t = (start + np.arange(size)) / RATE
            out = np.zeros(size)
            if music:
                for number in range(max(0, int((t[0] - TAIL) // CHORD)), int(t[-1] // CHORD) + 1):
                    mood = at(number * CHORD + 0.5).get("mood")
                    since = t - number * CHORD
                    inside = (since >= 0) & (since < CHORD + TAIL)
                    if inside.any():
                        out[inside] += _pad(since[inside], number, mood if mood in MOODS else "calm")
            if nature:
                for scene in scenes:
                    kind = NOISES.get(scene.get("effect"))
                    end = scene["start"] + scene["length"]
                    if kind and scene["start"] - 1 < t[-1] and end + 1 > t[0]:
                        out += _noise(kind, start, size) * np.clip(t - scene["start"] + 0.5, 0, 1) * np.clip(end + 0.5 - t, 0, 1)
            out *= np.clip(t / 1.5, 0, 1) * np.clip((total - t) / 2.5, 0, 1)
            file.writeframes((np.tanh(out) * 32000).astype("<i2").tobytes())
