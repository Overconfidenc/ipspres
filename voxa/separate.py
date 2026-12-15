"""Отделение голоса. Без установленной модели анализ идёт по исходному моно и честно об этом говорит."""

from __future__ import annotations

import numpy as np

from voxa.util import Reject, SR


def separate(samples: np.ndarray, mode: str, likely_mix: bool) -> tuple[np.ndarray, bool]:
    mode = (mode or "auto").lower()
    if mode not in {"auto", "on", "off"}:
        raise ValueError("Режим отделения: auto, on или off.")
    should = mode == "on" or (mode == "auto" and likely_mix)
    if not should:
        return samples, False
    vocal = _try_model(samples)
    if vocal is None:
        return samples, False
    vocal_rms = float(np.sqrt(np.mean(vocal**2) + 1e-12))
    full_rms = float(np.sqrt(np.mean(samples**2) + 1e-12))
    if full_rms > 1e-4 and vocal_rms < 0.02 * full_rms:
        raise Reject("quality.no_voice", "Голос в записи не найден.")
    return vocal.astype(np.float32), True


def _try_model(samples: np.ndarray) -> np.ndarray | None:
    """Крючок для модели класса Demucs. Пока пакет не подключён, возвращает None."""
    try:
        import demucs  # type: ignore  # noqa: F401
    except Exception:
        return None
    del demucs
    del samples
    return None
