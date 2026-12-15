"""Синтез контрольных фраз. Это не пение, а сигнал с известной высотой."""

from __future__ import annotations

import numpy as np

from voxa.util import SR, midi_name, midi_to_hz


def tone(
    midi: float,
    dur: float,
    amp: float = 0.25,
    cents: float = 0.0,
    vibrato_hz: float = 0.0,
    vibrato_cents: float = 0.0,
    glide_s: float = 0.0,
    glide_cents: float = 0.0,
    harmonics: bool = True,
    noise: float = 0.0,
    sr: int = SR,
) -> np.ndarray:
    count = max(1, int(dur * sr))
    t = np.arange(count, dtype=np.float64) / sr
    curve = np.full(count, cents, dtype=np.float64)
    glide_n = min(count, int(glide_s * sr))
    if glide_n > 1:
        curve[:glide_n] = np.linspace(glide_cents, cents, glide_n)
    if vibrato_hz and vibrato_cents:
        curve += vibrato_cents * np.sin(2 * np.pi * vibrato_hz * t)
    freq = midi_to_hz(midi) * (2.0 ** (curve / 1200.0))
    phase = 2 * np.pi * np.cumsum(freq) / sr
    if harmonics:
        wave = np.sin(phase)
        wave += 0.55 * np.sin(2 * phase)
        wave += 0.28 * np.sin(3 * phase)
        wave += 0.14 * np.sin(4 * phase)
    else:
        wave = np.sin(phase)
    wave = wave / (np.max(np.abs(wave)) + 1e-9)
    if noise:
        rng = np.random.default_rng(int(midi * 10 + dur * 100) & 0xFFFFFFFF)
        wave = wave + rng.normal(0, 1, count) * noise
        wave = wave / (np.max(np.abs(wave)) + 1e-9)
    audio = (amp * wave).astype(np.float32)
    return _fade(audio, sr)


def silence(dur: float, sr: int = SR) -> np.ndarray:
    return np.zeros(max(1, int(dur * sr)), dtype=np.float32)


def breath(dur: float, amp: float = 0.05, sr: int = SR, seed: int = 3) -> np.ndarray:
    rng = np.random.default_rng(seed)
    noise = rng.normal(0, 1, max(1, int(dur * sr))).astype(np.float32)
    kernel = np.ones(60, dtype=np.float32) / 60
    noise = np.convolve(noise, kernel, mode="same")
    noise *= amp / (np.max(np.abs(noise)) + 1e-9)
    return _fade(noise.astype(np.float32), sr)


def join(chunks: list[np.ndarray]) -> np.ndarray:
    if not chunks:
        return np.zeros(1, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32)


def scale(root_midi: int, steps: list[int], note_dur: float = 0.36, gap: float = 0.08, amp: float = 0.25):
    chunks = []
    expected = []
    clock = 0.0
    for step in steps:
        midi = root_midi + step
        chunks.append(tone(midi, note_dur, amp=amp))
        expected.append({"name": midi_name(midi), "midi": midi, "start": clock, "end": clock + note_dur})
        clock += note_dur
        chunks.append(silence(gap))
        clock += gap
    return join(chunks), expected


def steady(midi: float, dur: float = 1.2, cents: float = 0.0, amp: float = 0.25) -> np.ndarray:
    return tone(midi, dur, amp=amp, cents=cents)


def scenario_phrase() -> np.ndarray:
    """Фраза в духе раздела 9 спецификации: ля минор, вибрато, короткий подъезд, три широкие квинты."""
    chunks = [
        silence(0.3),
        tone(57, 0.55, amp=0.16),
        silence(0.07),
        tone(60, 0.5, amp=0.2),
        silence(0.07),
        tone(64, 1.15, amp=0.3, vibrato_hz=5.4, vibrato_cents=35),
        silence(0.07),
        tone(62, 0.08, amp=0.18),
        silence(0.07),
        tone(69, 0.62, amp=0.26, glide_s=0.09, glide_cents=-70),
        silence(0.07),
        tone(64, 0.48, amp=0.18),
        breath(0.26, amp=0.045, seed=11),
        tone(69, 0.42, amp=0.16),
        silence(0.07),
        tone(76, 0.42, amp=0.18, cents=34),
        silence(0.07),
        tone(69, 0.4, amp=0.16),
        silence(0.07),
        tone(76, 0.42, amp=0.18, cents=41),
        silence(0.07),
        tone(69, 0.4, amp=0.16),
        silence(0.07),
        tone(76, 0.46, amp=0.18, cents=38),
        silence(0.07),
        tone(77, 0.08, amp=0.16),
    ]
    phrase = join(chunks)
    # Первая половина — с раздуванием громкости, вторая ровнее.
    split = int(4.2 * SR)
    if split < len(phrase):
        env = np.ones(len(phrase), dtype=np.float32)
        head = np.linspace(0, 1, split, dtype=np.float32)
        env[:split] = 0.62 + 0.38 * np.sin(np.pi * head)
        phrase = phrase * env
    return phrase.astype(np.float32)


def shifted_phrase(cents: float = 40.0) -> np.ndarray:
    chunks = []
    for midi in (69, 71, 72, 74, 76, 74, 72):
        chunks.append(tone(midi, 0.42, amp=0.24, cents=cents))
        chunks.append(silence(0.07))
    return join(chunks)


def strain_phrase() -> np.ndarray:
    chunks = [
        tone(60, 0.55, amp=0.3),
        silence(0.08),
        tone(64, 0.55, amp=0.3),
        silence(0.08),
        tone(67, 0.55, amp=0.3),
        silence(0.08),
        tone(76, 0.7, amp=0.22, harmonics=False, noise=0.4),
    ]
    return join(chunks)


def clean_high_phrase() -> np.ndarray:
    chunks = [
        tone(60, 0.55, amp=0.3),
        silence(0.08),
        tone(64, 0.55, amp=0.28),
        silence(0.08),
        tone(67, 0.55, amp=0.26),
        silence(0.08),
        tone(76, 0.7, amp=0.14),
    ]
    return join(chunks)


def voice_over_guitar() -> np.ndarray:
    """Голос громче короткой гитарной ноты другой высоты."""
    voice = tone(69, 1.3, amp=0.32)
    guitar = tone(54, 1.3, amp=0.07, harmonics=True)
    guitar = guitar[: len(voice)]
    return (voice + guitar).astype(np.float32)


def _fade(audio: np.ndarray, sr: int, ms: float = 8.0) -> np.ndarray:
    n = min(len(audio) // 2, int(sr * ms / 1000))
    if n < 2:
        return audio
    ramp = np.linspace(0, 1, n, dtype=np.float32)
    audio = audio.copy()
    audio[:n] *= ramp
    audio[-n:] *= ramp[::-1]
    return audio
