"""Контур высоты: pYIN, лечение коротких октавных срывов, запасной оценщик."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from voxa.activity import _slice, frame_count
from voxa.util import CONF_MIN, FMAX, FMIN, FRAME, HOP, HOP_S, SR, hz_to_midi, midi_to_hz


@dataclass
class PitchFrame:
    time_s: float
    f0_hz: float | None
    confidence: float
    voiced: bool
    source: str = "pyin"


def track(samples: np.ndarray, labels: list[str]) -> list[PitchFrame]:
    import librosa

    f0, _voiced_flag, voiced_prob = librosa.pyin(
        np.asarray(samples, dtype=np.float32),
        fmin=FMIN,
        fmax=FMAX,
        sr=SR,
        frame_length=FRAME,
        hop_length=HOP,
        center=True,
        fill_na=np.nan,
    )
    count = max(len(labels), len(f0))
    frames: list[PitchFrame] = []
    for i in range(count):
        time_s = i * HOP_S
        label = labels[i] if i < len(labels) else "silence"
        freq = float(f0[i]) if i < len(f0) and np.isfinite(f0[i]) else None
        conf = float(voiced_prob[i]) if i < len(voiced_prob) and np.isfinite(voiced_prob[i]) else 0.0
        keep = label == "voiced" and freq is not None and freq > 0
        frames.append(
            PitchFrame(
                time_s=round(time_s, 4),
                f0_hz=freq if keep else None,
                confidence=round(conf, 4),
                voiced=bool(keep),
                source="pyin",
            )
        )
    _fix_octave_runs(frames)
    _apply_fallback(samples, frames, labels)
    return frames


def _midi_of(frame: PitchFrame) -> float | None:
    if frame.f0_hz is None or frame.f0_hz <= 0:
        return None
    return hz_to_midi(frame.f0_hz)


def _set_midi(frame: PitchFrame, midi: float, source: str | None = None) -> None:
    frame.f0_hz = float(midi_to_hz(midi))
    if source:
        frame.source = source


def _fix_octave_runs(frames: list[PitchFrame]) -> None:
    """Короткий участок, который отличается от обоих соседей на октаву, притягивается к ним.

    Серия длиннее 120 мс не лечится: это может быть настоящий скачок.
    """
    midis = [_midi_of(frame) for frame in frames]
    n = len(midis)
    i = 0
    while i < n:
        if midis[i] is None:
            i += 1
            continue
        prev = i - 1
        while prev >= 0 and midis[prev] is None:
            prev -= 1
        if prev < 0 or abs(midis[i] - midis[prev]) < 9:
            i += 1
            continue
        j = i
        while (
            j + 1 < n
            and midis[j + 1] is not None
            and abs(midis[j + 1] - midis[i]) < 2.5
            and abs(midis[j + 1] - midis[prev]) > 9
        ):
            j += 1
        nxt = j + 1
        while nxt < n and midis[nxt] is None:
            nxt += 1
        dur = (j - i + 1) * HOP_S
        if (
            dur <= 0.12
            and nxt < n
            and midis[nxt] is not None
            and abs(midis[prev] - midis[nxt]) < 2.5
        ):
            target = (midis[prev] + midis[nxt]) / 2.0
            shift = round((target - midis[i]) / 12.0) * 12.0
            if abs(shift) >= 12 and abs((midis[i] + shift) - target) < 2.5:
                for k in range(i, j + 1):
                    midis[k] = midis[k] + shift
                    _set_midi(frames[k], midis[k])
        i = j + 1


def _apply_fallback(samples: np.ndarray, frames: list[PitchFrame], labels: list[str]) -> None:
    """Если на озвученном участке длиннее 200 мс уверенность pYIN ниже 0.4, кадры переоцениваются."""
    n = min(len(frames), len(labels))
    i = 0
    while i < n:
        low = labels[i] == "voiced" and frames[i].confidence < 0.4
        if not low:
            i += 1
            continue
        j = i
        while j < n and labels[j] == "voiced" and frames[j].confidence < 0.4:
            j += 1
        if (j - i) * HOP_S > 0.2:
            _fill_yin(samples, frames, i, j)
        i = j


def _fill_yin(samples: np.ndarray, frames: list[PitchFrame], start: int, end: int) -> None:
    import librosa

    f0 = librosa.yin(
        np.asarray(samples, dtype=np.float32),
        fmin=FMIN,
        fmax=FMAX,
        sr=SR,
        frame_length=FRAME,
        hop_length=HOP,
        center=True,
    )
    for k in range(start, min(end, len(f0), len(frames))):
        if frames[k].f0_hz:
            continue
        freq = float(f0[k])
        if not np.isfinite(freq) or freq <= 0:
            continue
        frames[k].f0_hz = freq
        frames[k].voiced = True
        frames[k].source = "fallback"
        if frames[k].confidence < 0.4:
            frames[k].confidence = 0.4


def contour_rows(frames: list[PitchFrame]) -> list[list[float]]:
    rows = []
    for frame in frames:
        if not frame.voiced or frame.f0_hz is None or frame.confidence < CONF_MIN:
            continue
        rows.append([round(frame.time_s, 4), round(hz_to_midi(frame.f0_hz), 3), round(frame.confidence, 3)])
    return rows


def exercise_cents(samples: np.ndarray, sr: int) -> list[list[float]]:
    """Короткое упражнение: отклонение от ближайшего полутона, без полного отчёта."""
    audio = np.asarray(samples, dtype=np.float32)
    if sr != SR:
        import librosa

        audio = librosa.resample(audio, orig_sr=sr, target_sr=SR).astype(np.float32)
    if len(audio) > SR * 5:
        audio = audio[: SR * 5]
    count = frame_count(len(audio))
    rows = []
    step = 2
    for i in range(0, count, step):
        freq, conf = _yin_frame(_slice(audio, i))
        if freq is None or conf < 0.45:
            continue
        midi = hz_to_midi(freq)
        cents = (midi - round(midi)) * 100.0
        rows.append([round(i * HOP_S, 4), round(cents, 2), round(conf, 3)])
    return rows


def _yin_frame(frame: np.ndarray) -> tuple[float | None, float]:
    windowed = frame * np.hanning(len(frame)).astype(np.float32)
    if float(np.dot(windowed, windowed)) < 1e-6:
        return None, 0.0
    tau_min = max(2, int(SR / FMAX))
    tau_max = min(len(windowed) // 2 - 1, int(SR / FMIN))
    if tau_max <= tau_min:
        return None, 0.0
    corr = np.correlate(windowed, windowed, mode="full")
    corr = corr[len(corr) // 2 :]
    diff = corr[0] - corr
    cmnd = np.ones(tau_max + 1, dtype=np.float64)
    running = 0.0
    for tau in range(1, tau_max + 1):
        running += diff[tau]
        cmnd[tau] = diff[tau] * tau / (running + 1e-12)
    region = cmnd[tau_min : tau_max + 1]
    best = int(np.argmin(region)) + tau_min
    confidence = float(1.0 - cmnd[best])
    if cmnd[best] > 0.2:
        return None, confidence
    if 0 < best < tau_max:
        y0, y1, y2 = cmnd[best - 1], cmnd[best], cmnd[best + 1]
        denom = y0 - 2 * y1 + y2
        if abs(denom) > 1e-12:
            best = best + (y0 - y2) / (2 * denom)
    return float(SR / best), max(0.0, min(1.0, confidence))
