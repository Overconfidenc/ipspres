"""Общие величины и перевод высоты. Модули анализа опираются только на них."""

from __future__ import annotations

import math
from typing import Iterable

SR = 22050
HOP = 256
FRAME = 2048
FMIN = 70.0
FMAX = 1000.0
CONF_MIN = 0.45
HOP_S = HOP / SR

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
TONIC_INDEX = {name: i for i, name in enumerate(NOTE_NAMES)}

INTERVAL_NAMES = {
    0: "P1",
    1: "m2",
    2: "M2",
    3: "m3",
    4: "M3",
    5: "P4",
    6: "TT",
    7: "P5",
    8: "m6",
    9: "M6",
    10: "m7",
    11: "M7",
    12: "P8",
}


def cents_between(f1: float, f0: float) -> float:
    if f0 <= 0 or f1 <= 0:
        return 0.0
    return 1200.0 * math.log2(f1 / f0)


def hz_to_midi(freq: float) -> float:
    return 69.0 + 12.0 * math.log2(freq / 440.0)


def midi_to_hz(midi: float) -> float:
    return 440.0 * (2.0 ** ((midi - 69.0) / 12.0))


def midi_name(midi: float) -> str:
    rounded = int(round(midi))
    return f"{NOTE_NAMES[rounded % 12]}{rounded // 12 - 1}"


def cents_off_equal(midi: float) -> float:
    nearest = round(midi)
    return (midi - nearest) * 100.0


def median(values: Iterable[float]) -> float:
    data = sorted(values)
    if not data:
        raise ValueError("пустая выборка")
    mid = len(data) // 2
    if len(data) % 2:
        return float(data[mid])
    return (data[mid - 1] + data[mid]) / 2.0


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


class Reject(Exception):
    """Разбор не начинается: в отчёте остаётся одна причина."""

    def __init__(self, code: str, text: str):
        super().__init__(text)
        self.code = code
        self.text = text
