"""Интонация относительно лада или эталонной мелодии."""

from __future__ import annotations

import math

from voxa.profiles import Profile
from voxa.segment import Note
from voxa.util import INTERVAL_NAMES, TONIC_INDEX, median, midi_name

MAJOR_STEPS = (0, 2, 4, 5, 7, 9, 11)
MINOR_STEPS = (0, 2, 3, 5, 7, 8, 10)


def annotate(
    notes: list[Note],
    key: dict | None,
    profile: Profile,
    reference: list[dict] | None = None,
) -> dict:
    extras: list[Note] = []
    missing: list[dict] = []
    matched: dict[int, float] = {}
    if reference:
        matched, extras, missing = align(notes, reference)
    for note in notes:
        if reference and note.id not in matched and note in extras:
            note.intonation = {
                "target_midi": None,
                "target_name": None,
                "error_cents": None,
                "sign": None,
                "status": "extra",
                "weight": 0.0,
            }
            continue
        if reference and note.id in matched:
            target = matched[note.id]
        else:
            target = _target_midi(note.midi_center, key)
        error = (note.midi_center - target) * 100.0
        status = _status(note, error, profile)
        weight = note.duration_s if note.role == "pillar" and status != "extra" else 0.0
        note.intonation = {
            "target_midi": round(float(target), 3),
            "target_name": midi_name(target),
            "error_cents": round(error, 2),
            "sign": "sharp" if error > 0 else "flat" if error < 0 else "even",
            "status": status,
            "weight": round(weight, 4),
        }
    return {
        "bias": _bias(notes),
        "intervals": _intervals(notes, profile),
        "missing": missing,
    }


def align(notes: list[Note], reference: list[dict]) -> tuple[dict[int, float], list[Note], list[dict]]:
    candidates = []
    for note in notes:
        for index, ref in enumerate(reference):
            overlap = _overlap(note.start_s, note.end_s, ref["start_s"], ref["end_s"])
            if overlap > 0.02:
                candidates.append((overlap, note.id, index))
    candidates.sort(key=lambda item: item[0], reverse=True)
    used_notes: set[int] = set()
    used_refs: set[int] = set()
    matched: dict[int, float] = {}
    for overlap_s, note_id, ref_index in candidates:
        if note_id in used_notes or ref_index in used_refs:
            continue
        used_notes.add(note_id)
        used_refs.add(ref_index)
        matched[note_id] = float(reference[ref_index]["midi"])
    for note in notes:
        if note.id in matched:
            continue
        for other in notes:
            if other.id not in matched or other.id == note.id:
                continue
            if min(abs(other.start_s - note.end_s), abs(note.start_s - other.end_s)) > 0.12:
                continue
            for index, ref in enumerate(reference):
                if index not in used_refs or abs(float(ref["midi"]) - matched[other.id]) > 0.1:
                    continue
                if _overlap(note.start_s, note.end_s, ref["start_s"], ref["end_s"]) > 0.02:
                    matched[note.id] = float(ref["midi"])
                    used_notes.add(note.id)
                    break
            if note.id in matched:
                break
    extras = [note for note in notes if note.role == "pillar" and note.id not in matched]
    missing = []
    for index, ref in enumerate(reference):
        if index in used_refs:
            continue
        if any(_overlap(note.start_s, note.end_s, ref["start_s"], ref["end_s"]) > 0.02 for note in notes if note.id in matched):
            continue
        missing.append(ref)
    return matched, extras, missing


def _overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def _target_midi(midi: float, key: dict | None) -> float:
    if not key or key.get("mode") not in {"major", "minor"}:
        return float(round(midi))
    steps = MAJOR_STEPS if key["mode"] == "major" else MINOR_STEPS
    root = TONIC_INDEX[key["tonic"]]
    allowed = {(root + step) % 12 for step in steps}
    best = float(round(midi))
    best_dist = 99.0
    for cand in range(math.floor(midi) - 2, math.ceil(midi) + 3):
        if cand % 12 not in allowed:
            continue
        dist = abs(cand - midi)
        if dist < best_dist:
            best_dist = dist
            best = float(cand)
    return best


def _status(note: Note, error: float, profile: Profile) -> str:
    absolute = abs(error)
    allowed_scoop = (
        "scoop" in note.flags
        and note.scoop_ms is not None
        and note.scoop_ms <= profile.scoop_ms
    )
    has_vibrato = bool(note.vibrato and note.vibrato.get("has_vibrato"))
    if absolute > profile.out_cents:
        return "out"
    if absolute <= profile.good_cents and (has_vibrato or allowed_scoop):
        return "expressive"
    if absolute <= profile.good_cents:
        return "in"
    return "edge"


def _bias(notes: list[Note]) -> dict | None:
    scored = [
        note
        for note in notes
        if note.role == "pillar" and note.intonation and note.intonation.get("error_cents") is not None
    ]
    if len(scored) < 4:
        return None
    errors = [note.intonation["error_cents"] for note in scored]
    med = median(errors)
    if med >= 15 and sum(1 for error in errors if error > 0) / len(errors) >= 2 / 3:
        sign = "sharp"
    elif med <= -15 and sum(1 for error in errors if error < 0) / len(errors) >= 2 / 3:
        sign = "flat"
    else:
        return None
    return {
        "sign": sign,
        "median_error_cents": round(med, 1),
        "same_sign_count": sum(1 for error in errors if (error > 0 if sign == "sharp" else error < 0)),
        "note_count": len(errors),
        "start_s": scored[0].start_s,
        "end_s": scored[-1].end_s,
    }


def _intervals(notes: list[Note], profile: Profile) -> list[dict]:
    pillars = [
        note
        for note in notes
        if note.role == "pillar"
        and note.intonation
        and note.intonation.get("target_midi") is not None
        and note.intonation.get("status") != "extra"
    ]
    groups: dict[tuple[str, str], list[dict]] = {}
    for left, right in zip(pillars, pillars[1:]):
        target = right.intonation["target_midi"] - left.intonation["target_midi"]
        sung = right.midi_center - left.midi_center
        error = (sung - target) * 100.0
        if abs(error) <= profile.good_cents:
            continue
        semis = int(round(target))
        if semis == 0:
            continue
        direction = "ascending" if semis > 0 else "descending"
        name = INTERVAL_NAMES.get(abs(semis), f"{abs(semis)}")
        if abs(semis) > 12:
            name = f"{abs(semis)}"
        groups.setdefault((direction, name), []).append(
            {
                "error_cents": error,
                "start_s": left.start_s,
                "end_s": right.end_s,
            }
        )
    found = []
    for (direction, name), items in groups.items():
        if len(items) < 3:
            continue
        errors = [item["error_cents"] for item in items]
        found.append(
            {
                "direction": direction,
                "interval": name,
                "count": len(items),
                "median_error_cents": round(median(errors), 1),
                "start_s": items[0]["start_s"],
                "end_s": items[-1]["end_s"],
            }
        )
    found.sort(key=lambda item: (item["count"], abs(item["median_error_cents"])), reverse=True)
    return found
