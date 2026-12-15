"""Фразы по паузам и дыханию. Сетка — только если дан клик или эталон."""

from __future__ import annotations

from voxa.segment import Note
from voxa.util import median


def build(notes: list[Note], breaths: list[dict]) -> list[dict]:
    if not notes:
        return []
    groups: list[list[Note]] = [[notes[0]]]
    for previous, note in zip(notes, notes[1:]):
        gap = note.start_s - previous.end_s
        breath = _breath_between(previous.end_s, note.start_s, breaths)
        if gap > 0.18 or breath > 0.18:
            groups.append([note])
        else:
            groups[-1].append(note)
    phrases = []
    for index, group in enumerate(groups, start=1):
        pillars = [note for note in group if note.role == "pillar" and note.intonation]
        worst = None
        if pillars:
            worst = max(pillars, key=lambda note: abs(note.intonation.get("error_cents") or 0.0))
        phrases.append(
            {
                "id": index,
                "start_s": round(group[0].start_s, 4),
                "end_s": round(group[-1].end_s, 4),
                "pillar_count": len(pillars),
                "note_ids": [note.id for note in group],
                "worst_note_id": worst.id if worst else None,
                "shape": None,
                "contrast_db": None,
            }
        )
    return phrases


def _breath_between(start: float, end: float, breaths: list[dict]) -> float:
    total = 0.0
    for breath in breaths:
        overlap = min(end, breath["end_s"]) - max(start, breath["start_s"])
        if overlap > 0:
            total += overlap
    return total


def grid(notes: list[Note], beats: list[float] | None) -> dict | None:
    if not beats:
        return None
    pillars = [note for note in notes if note.role == "pillar"]
    if not pillars:
        return None
    offsets = []
    for note in pillars:
        nearest = min(beats, key=lambda beat: abs(beat - note.start_s))
        offset = (note.start_s - nearest) * 1000.0
        offsets.append(offset)
        if note.intonation is not None:
            note.intonation["offset_ms"] = round(offset, 1)
    return {
        "median_offset_ms": round(median(offsets), 1),
        "early_ratio": round(sum(1 for offset in offsets if offset < -40) / len(offsets), 3),
        "late_ratio": round(sum(1 for offset in offsets if offset > 40) / len(offsets), 3),
        "beat_count": len(beats),
    }
