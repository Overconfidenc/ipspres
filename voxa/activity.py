"""Вокальная активность: тишина, дыхание, озвученный голос, шум."""

from __future__ import annotations

import numpy as np

from voxa.util import FRAME, HOP, HOP_S, SR


def frame_count(n_samples: int) -> int:
    if n_samples <= 0:
        return 0
    return int(np.ceil(n_samples / HOP))


def _slice(samples: np.ndarray, index: int) -> np.ndarray:
    center = index * HOP
    start = center - FRAME // 2
    end = start + FRAME
    if start >= 0 and end <= len(samples):
        return samples[start:end]
    frame = np.zeros(FRAME, dtype=np.float32)
    src_start = max(0, start)
    src_end = min(len(samples), end)
    dst_start = src_start - start
    frame[dst_start : dst_start + (src_end - src_start)] = samples[src_start:src_end]
    return frame


def _harmonicity(frame: np.ndarray) -> tuple[float, float]:
    windowed = frame * np.hanning(len(frame)).astype(np.float32)
    energy = float(np.dot(windowed, windowed)) + 1e-12
    spectrum = np.abs(np.fft.rfft(windowed)) + 1e-12
    flatness = float(np.exp(np.mean(np.log(spectrum))) / np.mean(spectrum))
    corr = np.correlate(windowed, windowed, mode="full")
    corr = corr[len(corr) // 2 :]
    lag_min = max(1, int(SR / 1000))
    lag_max = min(len(corr) - 1, int(SR / 70))
    if lag_max <= lag_min:
        return 0.0, flatness
    peak = float(np.max(corr[lag_min:lag_max]))
    return max(0.0, peak / energy), flatness


def label_activity(samples: np.ndarray) -> tuple[list[str], list[dict]]:
    count = frame_count(len(samples))
    if count == 0:
        return [], []
    rms = np.empty(count, dtype=np.float64)
    harm = np.empty(count, dtype=np.float64)
    flat = np.empty(count, dtype=np.float64)
    for i in range(count):
        frame = _slice(samples, i)
        rms[i] = float(np.sqrt(np.mean(frame**2) + 1e-12))
        harm[i], flat[i] = _harmonicity(frame)
    peak = float(np.percentile(rms, 95)) if count else 0.0
    # Порог от пика, а не от нижнего перцентиля: тихие ноты не должны становиться «паузой».
    silence_cut = max(peak * 0.04, 1e-4)
    raw = ["silence"] * count
    for i in range(count):
        if rms[i] < silence_cut:
            raw[i] = "silence"
        elif harm[i] >= 0.34:
            raw[i] = "voiced"
        elif harm[i] < 0.22 and flat[i] > 0.28 and rms[i] < max(peak * 0.55, silence_cut * 8):
            raw[i] = "breath"
        else:
            raw[i] = "unvoiced_noise"
    labels = _keep_breath_near_pause(raw)
    return labels, breath_intervals(labels)


def _keep_breath_near_pause(raw: list[str]) -> list[str]:
    labels = list(raw)
    n = len(labels)
    i = 0
    while i < n:
        if labels[i] != "breath":
            i += 1
            continue
        j = i
        while j < n and labels[j] == "breath":
            j += 1
        dur = (j - i) * HOP_S
        left = labels[i - 1] if i > 0 else "silence"
        right = labels[j] if j < n else "silence"
        near_pause = left in {"silence", "breath"} or right in {"silence", "breath"} or i == 0 or j == n
        if dur > 0.7 or not near_pause:
            for k in range(i, j):
                labels[k] = "unvoiced_noise"
        i = j
    return labels


def breath_intervals(labels: list[str]) -> list[dict]:
    spans = []
    i = 0
    n = len(labels)
    while i < n:
        if labels[i] != "breath":
            i += 1
            continue
        j = i
        while j < n and labels[j] == "breath":
            j += 1
        spans.append({"start_s": round(i * HOP_S, 4), "end_s": round(j * HOP_S, 4)})
        i = j
    return spans


def longest_run(labels: list[str], kind: str) -> float:
    best = 0
    current = 0
    for label in labels:
        if label == kind:
            current += 1
            best = max(best, current)
        else:
            current = 0
    return best * HOP_S
