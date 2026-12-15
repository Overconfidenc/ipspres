"""Приём записи и флаги пригодности."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from voxa.util import SR, Reject

_PEAK_TOO_QUIET = 10 ** (-24 / 20)


@dataclass
class Audio:
    samples: np.ndarray
    sr: int
    duration_s: float
    name: str
    peak: float
    clip_fraction: float
    noise_rms: float
    quality: dict


def load_audio(path: str | Path) -> tuple[np.ndarray, str]:
    import librosa

    source = Path(path)
    try:
        samples, _sr = librosa.load(str(source), sr=SR, mono=True)
    except Exception as exc:
        raise Reject(
            "quality.undecodable",
            "Файл не декодируется. WAV и FLAC читаются напрямую; для MP3 и M4A нужен ffmpeg.",
        ) from exc
    return np.asarray(samples, dtype=np.float32), source.name


def prepare_samples(samples: np.ndarray, sr: int) -> np.ndarray:
    audio = np.asarray(samples, dtype=np.float32)
    if audio.ndim > 1:
        audio = np.mean(audio, axis=-1 if audio.shape[-1] <= 8 else 0)
    audio = np.ascontiguousarray(audio, dtype=np.float32)
    if sr != SR:
        import librosa

        audio = librosa.resample(audio, orig_sr=sr, target_sr=SR).astype(np.float32)
    return audio


def frame_rms(samples: np.ndarray, win: int = 2048, hop: int = 512) -> np.ndarray:
    if len(samples) < win:
        return np.array([float(np.sqrt(np.mean(samples**2) + 1e-12))], dtype=np.float64)
    count = 1 + (len(samples) - win) // hop
    out = np.empty(count, dtype=np.float64)
    for i in range(count):
        chunk = samples[i * hop : i * hop + win]
        out[i] = float(np.sqrt(np.mean(chunk**2) + 1e-12))
    return out


def measure_quality(samples: np.ndarray) -> dict:
    peak = float(np.max(np.abs(samples))) if len(samples) else 0.0
    clip_fraction = float(np.mean(np.abs(samples) >= 0.99)) if len(samples) else 0.0
    rms = frame_rms(samples)
    cutoff = float(np.percentile(rms, 10))
    low = rms[rms <= cutoff + 1e-12]
    noise = float(np.median(low)) if len(low) else 0.0
    loud = float(np.percentile(rms, 90))
    return {
        "peak": peak,
        "clip_fraction": clip_fraction,
        "noise_rms": noise,
        "clipped": bool(clip_fraction >= 0.0005),
        "too_quiet": bool(peak < _PEAK_TOO_QUIET),
        "noisy": bool(loud > 0 and noise > 0.02 and noise < loud * 0.55 and noise > 0.22 * loud),
        "likely_mix": likely_mix(samples),
    }


def likely_mix(samples: np.ndarray, sr: int = SR) -> bool:
    """Эвристика: в паузах между всплесками среднечастотная энергия остаётся громкой и ритмичной."""
    win = 2048
    hop = 512
    if len(samples) < win * 4:
        return False
    window = np.hanning(win).astype(np.float32)
    freqs = np.fft.rfftfreq(win, 1.0 / sr)
    band = (freqs >= 300) & (freqs <= 2000)
    rms_list: list[float] = []
    mid_list: list[float] = []
    for start in range(0, len(samples) - win, hop):
        frame = samples[start : start + win] * window
        spec = np.abs(np.fft.rfft(frame))
        rms_list.append(float(np.sqrt(np.mean(frame**2) + 1e-12)))
        mid_list.append(float(np.sum(spec[band])))
    rms = np.asarray(rms_list)
    mid = np.asarray(mid_list)
    peak = float(np.percentile(rms, 95))
    if peak < 1e-4:
        return False
    burst = rms > 0.25 * peak
    hop_s = hop / sr
    min_frames = max(1, int(0.2 / hop_s))
    gap_mid: list[float] = []
    i = 0
    while i < len(rms):
        if burst[i] or rms[i] < 0.12 * peak:
            i += 1
            continue
        j = i
        while j < len(rms) and (not burst[j]) and rms[j] >= 0.12 * peak:
            j += 1
        if j - i >= min_frames:
            gap_mid.append(float(np.median(mid[i:j])))
        i = j
    if not gap_mid or not np.any(burst):
        return False
    if float(np.median(gap_mid)) < 0.35 * float(np.median(mid[burst])):
        return False
    env = rms - float(np.mean(rms))
    corr = np.correlate(env, env, mode="full")
    corr = corr[len(corr) // 2 :]
    min_lag = int(0.3 / hop_s)
    max_lag = min(len(corr) - 1, int(1.2 / hop_s))
    if max_lag <= min_lag or corr[0] <= 0:
        return False
    return bool(np.max(corr[min_lag:max_lag]) / corr[0] > 0.25)


def inspect(samples: np.ndarray, name: str = "audio") -> Audio:
    audio = np.asarray(samples, dtype=np.float32)
    duration = len(audio) / SR
    if duration < 0.4:
        raise Reject("quality.too_short", "Файл короче 0.4 с, разбор не начинается.")
    if duration > 600:
        raise Reject("quality.too_long", "Файл длиннее 10 минут, разбор не начинается.")
    measured = measure_quality(audio)
    quality = {
        "clipped": measured["clipped"],
        "too_quiet": measured["too_quiet"],
        "noisy": measured["noisy"],
        "likely_mix": measured["likely_mix"],
        "separation_applied": False,
    }
    return Audio(
        samples=audio,
        sr=SR,
        duration_s=duration,
        name=name,
        peak=measured["peak"],
        clip_fraction=measured["clip_fraction"],
        noise_rms=measured["noise_rms"],
        quality=quality,
    )
