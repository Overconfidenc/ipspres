"""Динамика фразы по громкости выделенного голоса."""

from __future__ import annotations

import numpy as np

from voxa.util import HOP, HOP_S, SR


def measure(samples: np.ndarray, phrases: list[dict], labels: list[str]) -> np.ndarray:
    envelope = _loudness(samples)
    for phrase in phrases:
        start = phrase["start_s"]
        end = phrase["end_s"]
        i0 = max(0, int(start / HOP_S))
        i1 = min(len(envelope), max(i0 + 1, int(end / HOP_S)))
        chunk = envelope[i0:i1]
        if len(chunk) == 0:
            phrase.update({"shape": "flat", "contrast_db": 0.0, "start_db": None, "end_db": None, "peak_db": None})
            continue
        sounding = _sounding(chunk)
        if len(sounding) < 3:
            phrase.update({"shape": "flat", "contrast_db": 0.0, "start_db": None, "end_db": None, "peak_db": None})
            continue
        head_n = max(1, min(len(sounding) // 5, int(0.12 / HOP_S)))
        start_db = float(np.median(sounding[:head_n]))
        end_db = float(np.median(sounding[-head_n:]))
        peak_index = int(np.argmax(chunk))
        peak_db = float(np.max(sounding))
        contrast = float(np.max(sounding) - np.min(sounding))
        dips = _dips(sounding, labels, i0)
        shape = _shape(start_db, end_db, peak_db, peak_index / max(1, len(chunk) - 1), contrast, bool(dips))
        phrase.update(
            {
                "shape": shape,
                "contrast_db": round(contrast, 2),
                "start_db": round(start_db, 2),
                "end_db": round(end_db, 2),
                "peak_db": round(peak_db, 2),
            }
        )
    return envelope


def note_loudness(envelope: np.ndarray, start_s: float, end_s: float) -> float | None:
    if len(envelope) == 0:
        return None
    i0 = max(0, int(start_s / HOP_S))
    i1 = min(len(envelope), max(i0 + 1, int(end_s / HOP_S)))
    if i1 <= i0:
        return None
    return float(np.median(envelope[i0:i1]))


def _loudness(samples: np.ndarray) -> np.ndarray:
    win = max(1, int(0.1 * SR))
    if len(samples) < win:
        rms = float(np.sqrt(np.mean(samples**2) + 1e-12))
        return np.array([20.0 * np.log10(rms + 1e-8)])
    kernel = np.ones(win, dtype=np.float64) / win
    power = np.convolve(samples.astype(np.float64) ** 2, kernel, mode="same")
    # Одна точка на кадр высоты.
    idx = np.arange(0, len(samples), HOP)
    idx = idx[idx < len(power)]
    rms = np.sqrt(power[idx] + 1e-12)
    return 20.0 * np.log10(rms + 1e-8)


def _sounding(chunk: np.ndarray) -> np.ndarray:
    """Паузы между нотами не считаются тихой динамикой фразы."""
    if len(chunk) == 0:
        return chunk
    peak = float(np.max(chunk))
    return chunk[chunk >= peak - 18.0]


def _dips(interior: np.ndarray, labels: list[str], label_offset: int) -> list[tuple[int, int]]:
    if len(interior) < 4:
        return []
    floor = float(np.median(interior)) - 6.0
    found = []
    i = 0
    while i < len(interior):
        if interior[i] >= floor:
            i += 1
            continue
        j = i
        while j < len(interior) and interior[j] < floor:
            j += 1
        if (j - i) * HOP_S >= 0.15 and not _mostly_unvoiced(labels, label_offset + i, label_offset + j):
            found.append((i, j))
        i = j
    return found


def _mostly_unvoiced(labels: list[str], start: int, end: int) -> bool:
    if not labels:
        return False
    start = max(0, min(start, len(labels)))
    end = max(start, min(end, len(labels)))
    chunk = labels[start:end]
    if not chunk:
        return False
    return sum(1 for label in chunk if label == "unvoiced_noise") / len(chunk) > 0.6


def _shape(start_db: float, end_db: float, peak_db: float, peak_rel: float, contrast: float, dips: bool) -> str:
    if dips:
        return "broken"
    if contrast < 3.5:
        return "flat"
    if end_db > start_db + 3 and peak_rel > 0.55:
        return "crescendo"
    if start_db > end_db + 3 and peak_rel < 0.45:
        return "diminuendo"
    if 0.3 <= peak_rel <= 0.7 and contrast >= 4 and peak_db > start_db + 2 and peak_db > end_db + 2:
        return "swell"
    if end_db > start_db + 3:
        return "crescendo"
    if start_db > end_db + 3:
        return "diminuendo"
    return "flat"
