"""Оценка лада по устойчивым нотам. Профиль Крумхансла — стартовые веса."""

from __future__ import annotations

import numpy as np

from voxa.segment import Note
from voxa.util import NOTE_NAMES, TONIC_INDEX

# Krumhansl & Kessler, 1982.
MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


def estimate(notes: list[Note], user_key: dict | None = None) -> dict | None:
    if user_key and user_key.get("tonic") and user_key.get("mode"):
        tonic = user_key["tonic"].replace("♯", "#").replace("♭", "b")
        tonic = _normalize_tonic(tonic)
        mode = user_key["mode"]
        if tonic not in TONIC_INDEX or mode not in {"major", "minor"}:
            raise ValueError("Тональность задаётся тоникой (C…B) и ладом major или minor.")
        return {
            "tonic": tonic,
            "mode": mode,
            "confidence": 1.0,
            "origin": "given",
            "alternatives": [],
        }
    pillars = [note for note in notes if note.role == "pillar"]
    if not pillars:
        return None
    hist = np.zeros(12, dtype=np.float64)
    for note in pillars:
        hist[int(round(note.midi_center)) % 12] += note.duration_s
    if float(hist.sum()) <= 0:
        return None
    scores: list[tuple[float, str, str]] = []
    for shift in range(12):
        rotated = np.roll(hist, -shift)
        scores.append((_corr(rotated, MAJOR), NOTE_NAMES[shift], "major"))
        scores.append((_corr(rotated, MINOR), NOTE_NAMES[shift], "minor"))
    scores.sort(key=lambda item: item[0], reverse=True)
    best, second = scores[0], scores[1]
    ambiguous_third = _third_is_ambiguous(hist, best[1])
    margin = best[0] - second[0]
    accepted = margin >= 0.045 and best[0] >= 0.4 and not ambiguous_third
    mode = best[2] if accepted else "unknown"
    return {
        "tonic": best[1],
        "mode": mode,
        "confidence": round(float(best[0]), 3),
        "origin": "estimated",
        "alternatives": [
            {"tonic": item[1], "mode": item[2], "score": round(float(item[0]), 3)} for item in scores[:2]
        ],
    }


def _normalize_tonic(tonic: str) -> str:
    flats = {"Db": "C#", "Eb": "D#", "Gb": "F#", "Ab": "G#", "Bb": "A#"}
    cleaned = tonic.strip().replace(" ", "")
    if len(cleaned) >= 2 and cleaned[1] in {"b", "#"}:
        letter = cleaned[0].upper() + cleaned[1]
    else:
        letter = cleaned[:1].upper()
    return flats.get(letter, letter)


def _corr(hist: np.ndarray, template: np.ndarray) -> float:
    left = hist - hist.mean()
    right = template - template.mean()
    denom = float(np.linalg.norm(left) * np.linalg.norm(right))
    if denom <= 1e-12:
        return 0.0
    return float(np.dot(left, right) / denom)


def _third_is_ambiguous(hist: np.ndarray, tonic: str) -> bool:
    root = TONIC_INDEX[tonic]
    minor_third = hist[(root + 3) % 12]
    major_third = hist[(root + 4) % 12]
    total = minor_third + major_third
    if total <= 0:
        return False
    return min(minor_third, major_third) >= 0.6 * max(minor_third, major_third)
