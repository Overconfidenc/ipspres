"""Сборка контура высоты в ноты и метки приёмов."""

from __future__ import annotations

from dataclasses import dataclass, field

from voxa.pitch import PitchFrame
from voxa.util import CONF_MIN, HOP_S, cents_off_equal, hz_to_midi, median, midi_name


@dataclass
class Note:
    id: int
    start_s: float
    end_s: float
    midi_center: float
    cents_off_equal: float
    stability_cents: float
    confidence: float
    role: str
    flags: list[str] = field(default_factory=list)
    scoop_ms: float | None = None
    vibrato: dict | None = None
    intonation: dict | None = None
    timbre: dict | None = None
    series: list[tuple[float, float]] = field(default_factory=list)

    @property
    def duration_s(self) -> float:
        return max(0.0, self.end_s - self.start_s)

    @property
    def name(self) -> str:
        return midi_name(self.midi_center)


def segment(frames: list[PitchFrame]) -> list[Note]:
    midis: list[float | None] = []
    for frame in frames:
        if frame.voiced and frame.f0_hz and frame.confidence >= CONF_MIN:
            midis.append(hz_to_midi(frame.f0_hz))
        else:
            midis.append(None)
    raw: list[tuple[int, int]] = []
    n = len(midis)
    i = 0
    while i < n:
        if midis[i] is None:
            i += 1
            continue
        start = i
        accepted = [midis[i]]
        center = midis[i]
        deviate_start: int | None = None
        j = i + 1
        end = n
        while j < n:
            if midis[j] is None:
                k = j
                while k < n and midis[k] is None:
                    k += 1
                if (k - j) * HOP_S > 0.05:
                    end = j
                    break
                j = k
                continue
            delta = (midis[j] - center) * 100.0
            if abs(delta) > 80:
                if deviate_start is None:
                    deviate_start = j
                if (j - deviate_start + 1) * HOP_S > 0.07:
                    end = deviate_start
                    break
            else:
                deviate_start = None
                accepted.append(midis[j])
                center = median(accepted)
            j += 1
        else:
            end = n
        if end > start:
            raw.append((start, end))
        i = max(end, start + 1)
    notes: list[Note] = []
    for start, end in raw:
        note = _build(frames, midis, start, end, len(notes) + 1)
        if note is not None:
            notes.append(note)
    notes.extend(_stable_low_confidence(frames, notes))
    notes.sort(key=lambda note: (note.start_s, note.id))
    for index, note in enumerate(notes, start=1):
        note.id = index
    return notes


def _stable_low_confidence(frames: list[PitchFrame], existing: list[Note]) -> list[Note]:
    """Устойчивый, но неуверенный контур тоже становится нотой. Случайный шум — нет."""
    occupied = [False] * len(frames)
    for note in existing:
        for index, frame in enumerate(frames):
            if note.start_s - 0.03 <= frame.time_s <= note.end_s + 0.03:
                occupied[index] = True
    midis: list[float | None] = []
    for index, frame in enumerate(frames):
        if occupied[index] or not frame.voiced or not frame.f0_hz or frame.confidence >= CONF_MIN:
            midis.append(None)
        else:
            midis.append(hz_to_midi(frame.f0_hz))
    spans: list[tuple[int, int]] = []
    index = 0
    while index < len(midis):
        if midis[index] is None:
            index += 1
            continue
        start = index
        center = midis[index]
        accepted = [midis[index]]
        end = index + 1
        while end < len(midis) and midis[end] is not None and abs(midis[end] - center) * 100 <= 80:
            accepted.append(midis[end])
            center = median(accepted)
            end += 1
        if (frames[end - 1].time_s + HOP_S - frames[start].time_s) >= 0.2:
            values = [value for value in midis[start:end] if value is not None]
            spread = _spread([(frames[start].time_s, value) for value in values], median(values), frames[start].time_s, frames[end - 1].time_s + HOP_S, 1)
            if spread <= 45:
                spans.append((start, end))
        index = end
    built = []
    for start, end in spans:
        # Центр считается по этим кадрам, даже если уверенность трекера низкая.
        for index in range(start, end):
            if frames[index].f0_hz and frames[index].confidence < CONF_MIN:
                frames[index].confidence = CONF_MIN
        note = _build(frames, midis, start, end, len(existing) + len(built) + 1)
        if note is not None and note.duration_s >= 0.2:
            built.append(note)
    return built


def _build(
    frames: list[PitchFrame],
    midis: list[float | None],
    start: int,
    end: int,
    note_id: int,
) -> Note | None:
    series = [(frames[k].time_s, midis[k]) for k in range(start, end) if midis[k] is not None]
    if not series:
        return None
    reliable = [
        (frames[k].time_s, midis[k])
        for k in range(start, end)
        if midis[k] is not None and frames[k].confidence >= CONF_MIN
    ]
    start_s = frames[start].time_s
    end_s = frames[end - 1].time_s + HOP_S
    duration = end_s - start_s
    if duration < 0.045:
        return None
    confs = [frames[k].confidence for k in range(start, end) if midis[k] is not None]
    center_series = reliable if len(reliable) >= 4 else series
    center = _inner_median(center_series, start_s, end_s, duration)
    role, flags = _role(series, duration)
    note = Note(
        id=note_id,
        start_s=round(start_s, 4),
        end_s=round(end_s, 4),
        midi_center=center,
        cents_off_equal=cents_off_equal(center),
        stability_cents=_spread(series, center, start_s, end_s, duration),
        confidence=median(confs) if confs else 0.0,
        role=role,
        flags=flags,
        series=series,
    )
    refresh_gestures(note)
    _round_note(note)
    return note


def _inner_values(series: list[tuple[float, float]], start_s: float, end_s: float, duration: float) -> list[float]:
    trim = 0.08 if duration < 0.5 else min(0.08, duration * 0.15)
    if duration < 0.16 or (end_s - start_s) <= trim * 2 + 0.02:
        return [midi for _time, midi in series]
    inner = [midi for time, midi in series if start_s + trim <= time <= end_s - trim]
    return inner or [midi for _time, midi in series]


def _inner_median(series, start_s, end_s, duration) -> float:
    return median(_inner_values(series, start_s, end_s, duration))


def _spread(series, center, start_s, end_s, duration) -> float:
    values = _inner_values(series, start_s, end_s, duration)
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    var = sum((value - mean) ** 2 for value in values) / len(values)
    # Разброс вокруг центра ноты, в центах.
    deviations = [(value - center) * 100.0 for value in values]
    mean_dev = sum(deviations) / len(deviations)
    var_dev = sum((item - mean_dev) ** 2 for item in deviations) / len(deviations)
    return var_dev**0.5


def _role(series: list[tuple[float, float]], duration: float) -> tuple[str, list[str]]:
    flags: list[str] = []
    if duration >= 0.09 and _is_portamento(series):
        flags.append("portamento")
        return "slide", flags
    if duration < 0.09:
        return "ornament", flags
    return "pillar", flags


def _is_portamento(series: list[tuple[float, float]]) -> bool:
    if len(series) < 6:
        return False
    midis = [midi for _time, midi in series]
    cut = max(1, len(midis) // 5)
    drift = (median(midis[-cut:]) - median(midis[:cut])) * 100.0
    if abs(drift) <= 150:
        return False
    diffs = [b - a for a, b in zip(midis, midis[1:]) if abs(b - a) > 1e-4]
    if not diffs:
        return False
    positive = sum(1 for item in diffs if item > 0) / len(diffs)
    return positive >= 0.75 or positive <= 0.25


def refresh_gestures(note: Note) -> None:
    note.flags = [flag for flag in note.flags if flag not in {"scoop", "fall", "vibrato"}]
    center = note.midi_center
    series = note.series
    if not series:
        note.scoop_ms = None
        return
    start = series[0][0]
    head = [(time, midi) for time, midi in series if time <= start + 0.12]
    note.scoop_ms = None
    if len(head) >= 3:
        third = max(1, len(head) // 3)
        first = median([midi for _time, midi in head[:third]])
        last = median([midi for _time, midi in head[-third:]])
        away = abs(first - center) * 100.0
        closer = abs(last - center) < abs(first - center) - 0.05
        if away >= 30 and closer:
            note.flags.append("scoop")
            arrived = None
            for time, midi in series:
                if abs(midi - center) * 100.0 <= 25:
                    arrived = time
                    break
            note.scoop_ms = round(((arrived if arrived is not None else head[-1][0]) - start) * 1000.0, 1)
    end = series[-1][0]
    if note.duration_s > 0.3:
        tail = [midi for time, midi in series if time >= end - 0.15]
        body = [midi for time, midi in series if time < end - 0.15]
        if tail and body and (median(body) - median(tail)) * 100.0 > 40:
            note.flags.append("fall")
    if note.vibrato and note.vibrato.get("has_vibrato"):
        note.flags.append("vibrato")


def _round_note(note: Note) -> None:
    note.midi_center = round(note.midi_center, 3)
    note.cents_off_equal = round(cents_off_equal(note.midi_center), 2)
    note.stability_cents = round(note.stability_cents, 2)
    note.confidence = round(note.confidence, 3)


def apply_center(note: Note, center: float, stability: float | None = None) -> None:
    note.midi_center = center
    note.cents_off_equal = cents_off_equal(center)
    if stability is not None:
        note.stability_cents = stability
    refresh_gestures(note)
    _round_note(note)


def public_note(note: Note) -> dict:
    data = {
        "id": note.id,
        "name": note.name,
        "start_s": note.start_s,
        "end_s": note.end_s,
        "midi_center": note.midi_center,
        "cents_off_equal": note.cents_off_equal,
        "stability_cents": note.stability_cents,
        "confidence": note.confidence,
        "role": note.role,
        "flags": list(note.flags),
        "vibrato": note.vibrato,
        "intonation": note.intonation,
    }
    if note.scoop_ms is not None:
        data["scoop_ms"] = note.scoop_ms
    if note.timbre is not None:
        data["timbre"] = note.timbre
    return data
