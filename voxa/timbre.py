"""Тембр, регистр и акустический признак напряжения. Это не диагноз."""

from __future__ import annotations

import math

import numpy as np

from voxa.dynamics import note_loudness
from voxa.segment import Note
from voxa.util import SR, median

_MIN_NOTES = 3


def analyze(samples: np.ndarray, notes: list[Note], phrases: list[dict], envelope: np.ndarray) -> dict:
    measured: list[tuple[Note, dict]] = []
    for note in notes:
        if note.role != "pillar" or note.duration_s < 0.2:
            continue
        features = _features(samples, note)
        if features is None:
            continue
        features["loudness_db"] = note_loudness(envelope, note.start_s, note.end_s)
        note.timbre = features
        measured.append((note, features))
    if len(measured) < _MIN_NOTES:
        return {"bridges": [], "strain": []}
    _assign_registers(measured)
    bridges = _bridges(measured)
    strain = _strain(measured, phrases)
    return {"bridges": bridges, "strain": strain}


def _features(samples: np.ndarray, note: Note) -> dict | None:
    i0 = max(0, int(note.start_s * SR))
    i1 = min(len(samples), int(note.end_s * SR))
    chunk = samples[i0:i1]
    if len(chunk) < int(0.2 * SR):
        return None
    margin = int(len(chunk) * 0.2)
    core = chunk[margin:-margin] if margin and len(chunk) > margin * 2 + 256 else chunk
    centroid, tilt = _spectrum(core)
    hnr = _hnr(core)
    formants = _formants(core)
    stable = formants is not None
    return {
        "centroid_hz": round(centroid, 1),
        "tilt": round(tilt, 4),
        "hnr_db": round(hnr, 2),
        "formants_hz": [round(value, 1) for value in formants] if formants else None,
        "formants_stable": stable,
        "register": "uncertain",
    }


def _spectrum(chunk: np.ndarray) -> tuple[float, float]:
    window = chunk[:4096] if len(chunk) > 4096 else chunk
    window = window * np.hanning(len(window))
    spec = np.abs(np.fft.rfft(window)) + 1e-12
    freqs = np.fft.rfftfreq(len(window), 1.0 / SR)
    band = (freqs >= 80) & (freqs <= 8000)
    centroid = float(np.sum(freqs[band] * spec[band]) / np.sum(spec[band]))
    fit_band = (freqs >= 300) & (freqs <= 5000)
    x = np.log(freqs[fit_band] + 1e-6)
    y = np.log(spec[fit_band])
    if len(x) < 8:
        return centroid, 0.0
    slope = float(np.polyfit(x, y, 1)[0])
    return centroid, slope


def _hnr(chunk: np.ndarray) -> float:
    frame = chunk[:2048] if len(chunk) >= 2048 else chunk
    frame = frame * np.hanning(len(frame))
    energy = float(np.dot(frame, frame)) + 1e-12
    corr = np.correlate(frame, frame, mode="full")
    corr = corr[len(corr) // 2 :]
    lag_min = max(1, int(SR / 1000))
    lag_max = min(len(corr) - 1, int(SR / 70))
    if lag_max <= lag_min:
        return 0.0
    peak = float(np.max(corr[lag_min:lag_max])) / energy
    peak = min(0.98, max(0.0, peak))
    if peak <= 0.02:
        return -10.0
    return float(10.0 * math.log10(peak / (1.0 - peak)))


def _lpc(frame: np.ndarray, order: int) -> np.ndarray | None:
    windowed = frame * np.hanning(len(frame))
    if len(windowed) <= order + 2:
        return None
    corr = np.correlate(windowed, windowed, mode="full")
    corr = corr[len(corr) // 2 : len(corr) // 2 + order + 1]
    if corr[0] <= 1e-8:
        return None
    try:
        coeffs = np.linalg.solve(scipy_toeplitz(corr[:-1]), corr[1:])
    except np.linalg.LinAlgError:
        return None
    return np.concatenate([[1.0], -coeffs])


def scipy_toeplitz(row: np.ndarray) -> np.ndarray:
    n = len(row)
    index = np.arange(n)
    return row[np.abs(index.reshape(-1, 1) - index)]


def _formants(chunk: np.ndarray) -> list[float] | None:
    order = 12
    need = int(0.03 * SR)
    if len(chunk) < need:
        return None
    centers = [int(len(chunk) * pos) for pos in (0.35, 0.5, 0.65)]
    tracks: list[list[float]] = []
    for center in centers:
        start = max(0, center - need // 2)
        frame = chunk[start : start + need]
        coeffs = _lpc(frame.astype(np.float64), order)
        if coeffs is None:
            continue
        roots = np.roots(coeffs)
        roots = roots[np.imag(roots) >= 0.01]
        freqs = []
        for root in roots:
            freq = float(np.arctan2(np.imag(root), np.real(root)) * SR / (2 * math.pi))
            bandwidth = float(-0.5 * SR / math.pi * np.log(max(1e-6, abs(root))))
            if 90 <= freq <= 4000 and bandwidth < 500:
                freqs.append(freq)
        freqs.sort()
        if len(freqs) >= 2:
            tracks.append(freqs[:3])
    if len(tracks) < 2:
        return None
    first = [track[0] for track in tracks]
    if float(np.std(first)) > 120:
        return None
    width = min(len(track) for track in tracks)
    return [float(np.median([track[i] for track in tracks])) for i in range(width)]


def _assign_registers(measured: list[tuple[Note, dict]]) -> None:
    midis = [note.midi_center for note, _features in measured]
    centroids = [features["centroid_hz"] for _note, features in measured]
    midi_mean, midi_std = float(np.mean(midis)), float(np.std(midis) or 1.0)
    cent_mean, cent_std = float(np.mean(centroids)), float(np.std(centroids) or 1.0)
    for note, features in measured:
        if not features["formants_stable"] or features["hnr_db"] < 6:
            features["register"] = "uncertain"
            continue
        height = (note.midi_center - midi_mean) / midi_std
        bright = (features["centroid_hz"] - cent_mean) / cent_std
        if height > 0.55 and bright > 0.15:
            features["register"] = "head"
        elif height < -0.25 and bright < 0.15:
            features["register"] = "chest"
        else:
            features["register"] = "mix"


def _bridges(measured: list[tuple[Note, dict]]) -> list[dict]:
    hnrs = [features["hnr_db"] for _note, features in measured]
    med_hnr = median(hnrs)
    found = []
    ordered = sorted(measured, key=lambda item: item[0].start_s)
    for (left, left_f), (right, right_f) in zip(ordered, ordered[1:]):
        gap = right.start_s - left.end_s
        if gap > 0.05 or gap < 0:
            continue
        if abs(left.midi_center - right.midi_center) > 4:
            continue
        if left_f["register"] == right_f["register"] or "uncertain" in {left_f["register"], right_f["register"]}:
            continue
        # Скачок — это срыв внутри перехода, а не обычный интервал между двумя ровными нотами.
        unstable = left.stability_cents > 28 or right.stability_cents > 28
        hnr_dip = min(left_f["hnr_db"], right_f["hnr_db"]) < med_hnr - 4
        if not unstable and not hnr_dip:
            continue
        left.flags.append("break")
        found.append(
            {
                "start_s": left.start_s,
                "end_s": right.end_s,
                "name_a": left.name,
                "name_b": right.name,
                "register_a": left_f["register"],
                "register_b": right_f["register"],
            }
        )
    return found


def _strain(measured: list[tuple[Note, dict]], phrases: list[dict]) -> list[dict]:
    del phrases
    midis = [note.midi_center for note, _features in measured]
    low, high = min(midis), max(midis)
    if high - low < 3:
        return []
    ceiling = low + 0.67 * (high - low)
    hnrs = [features["hnr_db"] for _note, features in measured]
    tilts = [features["tilt"] for _note, features in measured]
    louds = [features["loudness_db"] for _note, features in measured if features["loudness_db"] is not None]
    med_hnr = median(hnrs)
    med_tilt = median(tilts)
    med_loud = median(louds) if louds else None
    found = []
    for note, features in measured:
        loud = features["loudness_db"]
        if note.midi_center < ceiling:
            continue
        if features["hnr_db"] > med_hnr - 6:
            continue
        if features["tilt"] < med_tilt + 0.15:
            continue
        if med_loud is not None and loud is not None and loud > med_loud + 1:
            continue
        found.append(
            {
                "start_s": note.start_s,
                "end_s": note.end_s,
                "note_id": note.id,
                "name": note.name,
                "hnr_db": features["hnr_db"],
                "median_hnr_db": round(med_hnr, 2),
                "tilt": features["tilt"],
                "median_tilt": round(med_tilt, 4),
            }
        )
    return found
