"""Вибрато: ось колебания отделяется от ошибки строя."""

from __future__ import annotations

import math

import numpy as np

from voxa.pitch import PitchFrame
from voxa.segment import Note, apply_center
from voxa.util import HOP_S, hz_to_midi, median


def analyze(notes: list[Note], frames: list[PitchFrame]) -> None:
    del frames
    for note in notes:
        if note.role != "pillar" or note.duration_s < 0.28 or len(note.series) < 16:
            note.vibrato = None
            continue
        measured = measure([midi for _time, midi in note.series])
        if not measured:
            note.vibrato = None
            continue
        axis = measured.pop("axis_midi")
        residual = measured.pop("residual_cents")
        note.vibrato = measured
        if measured["has_vibrato"]:
            apply_center(note, axis, residual)


def measure(midis: list[float]) -> dict | None:
    if len(midis) < 16:
        return None
    values = np.asarray(midis, dtype=np.float64)
    # Окно длиннее периода вибрато, иначе медиана качается вместе с ним и раздувает размах.
    window = max(21, int(round(0.5 / HOP_S)) | 1)
    trend = _rolling_median(values, window)
    residual = (values - trend) * 100.0
    residual = residual - float(np.mean(residual))
    energy = float(np.dot(residual, residual))
    if energy < 1e-6:
        return _empty()
    corr = np.correlate(residual, residual, mode="full")
    corr = corr[len(corr) // 2 :]
    min_lag = max(2, int(round(1 / (8 * HOP_S))))
    max_lag = min(len(corr) - 1, int(round(1 / (4 * HOP_S))))
    if max_lag <= min_lag:
        return _empty()
    lags = np.arange(min_lag, max_lag + 1)
    best_lag = int(lags[int(np.argmax(corr[min_lag : max_lag + 1]))])
    peak_ratio = float(corr[best_lag] / (corr[0] + 1e-12))
    rate = (1.0 / HOP_S) / best_lag
    extent, regularity, coverage = _shape(residual, best_lag)
    has = (
        coverage >= 0.45
        and 4.2 <= rate <= 7.8
        and regularity >= 0.55
        and extent >= 10
        and peak_ratio >= 0.35
    )
    uneven = (
        not has
        and coverage >= 0.45
        and 4.2 <= rate <= 7.8
        and extent >= 10
        and peak_ratio >= 0.35
        and regularity < 0.55
    )
    leftover = _leftover(residual, rate) if has else _std(residual)
    return {
        "rate_hz": round(rate, 2),
        "extent_cents": round(extent, 1),
        "extent_full_cents": round(extent * 2.0, 1),
        "regularity": round(regularity, 3),
        "coverage": round(coverage, 3),
        "has_vibrato": bool(has),
        "uneven": bool(uneven),
        "axis_midi": float(np.median(trend)),
        "residual_cents": round(float(leftover), 2),
    }


def _empty() -> dict:
    return {
        "rate_hz": 0.0,
        "extent_cents": 0.0,
        "extent_full_cents": 0.0,
        "regularity": 0.0,
        "coverage": 0.0,
        "has_vibrato": False,
        "uneven": False,
        "axis_midi": 0.0,
        "residual_cents": 0.0,
    }


def _rolling_median(values: np.ndarray, window: int) -> np.ndarray:
    half = window // 2
    out = np.empty_like(values)
    for i in range(len(values)):
        chunk = values[max(0, i - half) : min(len(values), i + half + 1)]
        out[i] = float(np.median(chunk))
    return out


def _shape(residual: np.ndarray, lag: int) -> tuple[float, float, float]:
    spacing = max(4, int(lag * 0.65))
    positives = _spaced_peaks(residual, spacing, positive=True)
    negatives = _spaced_peaks(-residual, spacing, positive=True)
    peaks = [float(residual[i]) for i in positives] + [float(-residual[i]) for i in negatives]
    extent = float(median(peaks)) if peaks else 0.0
    if len(positives) >= 3:
        periods = np.diff(np.asarray(positives, dtype=np.float64))
        regularity = 1.0 - float(np.std(periods) / (np.mean(periods) + 1e-9))
        regularity = max(0.0, min(1.0, regularity))
        coverage = (positives[-1] - positives[0]) / max(1, len(residual) - 1)
    elif len(positives) == 2:
        regularity = 0.45
        coverage = (positives[-1] - positives[0]) / max(1, len(residual) - 1)
    else:
        regularity = 0.0
        coverage = 0.0
    return extent, regularity, max(0.0, min(1.0, coverage))


def _spaced_peaks(residual: np.ndarray, spacing: int, positive: bool) -> list[int]:
    found: list[int] = []
    for i in range(1, len(residual) - 1):
        if residual[i] < 6:
            continue
        if residual[i] < residual[i - 1] or residual[i] <= residual[i + 1]:
            continue
        if not found or i - found[-1] >= spacing:
            found.append(i)
        elif residual[i] > residual[found[-1]]:
            found[-1] = i
    return found


def _leftover(residual: np.ndarray, rate: float) -> float:
    t = np.arange(len(residual)) * HOP_S
    omega = 2 * math.pi * rate
    basis = np.column_stack([np.sin(omega * t), np.cos(omega * t)])
    try:
        coeff, *_rest = np.linalg.lstsq(basis, residual, rcond=None)
    except np.linalg.LinAlgError:
        return _std(residual)
    cleaned = residual - basis @ coeff
    return _std(cleaned)


def _std(values: np.ndarray) -> float:
    if len(values) < 2:
        return 0.0
    return float(np.std(values))
