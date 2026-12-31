"""Mưa, tuyết, hoa rơi, tàn lửa, bụi sáng. Vị trí chỉ phụ thuộc thời điểm nên các khung tính song song vẫn liền mạch."""

from functools import lru_cache

import cv2
import numpy as np

COUNT = {"rain": 150, "snow": 130, "petals": 26, "embers": 60, "dust": 55}
FINE = 4  # số bit lẻ của tọa độ, để hạt nhỏ trôi mượt


@lru_cache(maxsize=8)
def _seeds(effect: str) -> np.ndarray:
    """Mỗi hạt: x, y ban đầu, độ gần, pha, tốc độ riêng."""
    return np.random.default_rng(7).random((COUNT[effect], 5))


def _at(x: float, y: float) -> tuple[int, int]:
    return round(x * (1 << FINE)), round(y * (1 << FINE))


def add(frame: np.ndarray, effect: str, now: float) -> np.ndarray:
    if effect not in COUNT:
        return frame
    height, width = frame.shape[:2]
    unit = min(width, height) / 1080
    if effect == "petals":
        for x, y, z, phase, own in _seeds(effect):
            px = ((x + 0.03 * now * (0.6 + own)) % 1.1 - 0.05) * width + np.sin(now * 1.3 + phase * 6.3) * 40 * unit
            py = ((y + now * (0.05 + 0.07 * z)) % 1.1 - 0.05) * height
            size, turn = (7 + 11 * z) * unit, now * 70 * (own + 0.3) + phase * 360
            color = tuple(int(c * (0.75 + 0.25 * z)) for c in (255, 190, 208))
            cv2.ellipse(frame, _at(px, py), _at(size, max(1, size * (0.25 + 0.4 * abs(np.sin(now * 2 + phase * 6))))), turn, 0, 360, color, -1, cv2.LINE_AA, FINE)
        return frame
    w, h = width // 2, height // 2  # vẽ ở nửa cỡ cho nhanh, các hạt vốn mờ
    layer, half = np.zeros((h, w, 3), np.uint8), unit / 2
    for x, y, z, phase, own in _seeds(effect):
        if effect == "rain":
            fall = now * (1.5 + 1.1 * z)
            px, py, long = ((x - 0.12 * fall) % 1.1 - 0.05) * w, ((y + fall) % 1.2 - 0.1) * h, (40 + 60 * z) * half
            cv2.line(layer, _at(px, py), _at(px - long * 0.12 * w / h, py + long), (int(60 + 70 * z),) * 3, max(1, round(2.4 * half)), cv2.LINE_AA, FINE)
            continue
        if effect == "snow":
            px, py = (x + 0.02 * np.sin(now * 0.8 + phase * 6.3)) * w, ((y + now * (0.05 + 0.1 * z)) % 1.1 - 0.05) * h
            size, color = (2 + 6 * z * own) * half, (int(130 + 110 * z),) * 3
        elif effect == "embers":
            px, py = ((x + 0.03 * np.sin(now + phase * 6.3) + 0.02 * now) % 1.0) * w, (1.05 - (y + now * (0.06 + 0.12 * own)) % 1.1) * h
            glow = 0.55 + 0.45 * np.sin(now * (3 + 4 * own) + phase * 6.3)
            size, color = (1.8 + 3.2 * z) * half, (int(255 * glow), int(130 * glow), int(35 * glow))
        else:
            px, py = ((x + 0.012 * now * (own - 0.5)) % 1.0) * w, ((y - 0.008 * now * (0.4 + z)) % 1.0) * h
            glow = 0.35 + 0.35 * np.sin(now * (0.5 + own) + phase * 6.3)
            size, color = (2 + 5 * z) * half, (int(215 * glow), int(195 * glow), int(150 * glow))
        cv2.circle(layer, _at(px, py), max(1, _at(size, 0)[0]), color, -1, cv2.LINE_AA, FINE)
    if effect != "rain":
        layer = cv2.GaussianBlur(layer, (0, 0), 1.2 if effect != "dust" else 2.2)
    return cv2.add(frame, cv2.resize(layer, (width, height), interpolation=cv2.INTER_LINEAR))
