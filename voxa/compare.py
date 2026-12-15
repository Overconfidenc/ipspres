"""Сравнение двух дублей одного материала. «Лучше» говорится только про конкретный показатель."""

from __future__ import annotations

from voxa.util import median


def compare(left: dict, right: dict) -> dict:
    left_notes = [note for note in left.get("notes") or [] if note.get("role") == "pillar"]
    right_notes = [note for note in right.get("notes") or [] if note.get("role") == "pillar"]
    if not left_notes or not right_notes:
        return {
            "confirmed": True,
            "deltas": {},
            "findings": [
                {
                    "id": "c1",
                    "severity": "notice",
                    "time_s": [0, 0],
                    "code": "take.incomparable",
                    "facts": {},
                    "text": "В одном из дублей нет опорных нот, сравнивать строй не с чем.",
                }
            ],
        }
    shift = left_notes[0]["start_s"] - right_notes[0]["start_s"]
    shifted = []
    for note in right_notes:
        copy = dict(note)
        copy["start_s"] = note["start_s"] + shift
        copy["end_s"] = note["end_s"] + shift
        shifted.append(copy)
    pairs = _match(left_notes, shifted)
    left_errors, right_errors = [], []
    left_spread, right_spread = [], []
    for a, b in pairs:
        if a.get("intonation") and a["intonation"].get("error_cents") is not None:
            left_errors.append(abs(a["intonation"]["error_cents"]))
        if b.get("intonation") and b["intonation"].get("error_cents") is not None:
            right_errors.append(abs(b["intonation"]["error_cents"]))
        left_spread.append(a.get("stability_cents") or 0)
        right_spread.append(b.get("stability_cents") or 0)
    left_contrast = _contrast(left)
    right_contrast = _contrast(right)
    deltas = {
        "aligned_shift_s": round(shift, 3),
        "pair_count": len(pairs),
        "left_pitch_error_cents": round(median(left_errors), 1) if left_errors else None,
        "right_pitch_error_cents": round(median(right_errors), 1) if right_errors else None,
        "left_stability_cents": round(median(left_spread), 1) if left_spread else None,
        "right_stability_cents": round(median(right_spread), 1) if right_spread else None,
        "left_phrase_contrast_db": left_contrast,
        "right_phrase_contrast_db": right_contrast,
        "left_bridge_count": _bridges(left),
        "right_bridge_count": _bridges(right),
    }
    findings = []
    if left_errors and right_errors and abs(deltas["left_pitch_error_cents"] - deltas["right_pitch_error_cents"]) >= 5:
        if deltas["left_pitch_error_cents"] < deltas["right_pitch_error_cents"]:
            better, worse = left, right
            better_error, worse_error = deltas["left_pitch_error_cents"], deltas["right_pitch_error_cents"]
        else:
            better, worse = right, left
            better_error, worse_error = deltas["right_pitch_error_cents"], deltas["left_pitch_error_cents"]
        findings.append(
            {
                "id": "c1",
                "severity": "notice",
                "time_s": [0, 0],
                "code": "take.pitch_better",
                "facts": {
                    "better_name": _label(better),
                    "better_error": better_error,
                    "worse_error": worse_error,
                },
                "text": (
                    f"Дубль «{_label(better)}» ровнее по оси нот: медианная ошибка {better_error:.0f} центов "
                    f"против {worse_error:.0f}. Это сравнение строя, не общего качества."
                ),
            }
        )
    if left_contrast is not None and right_contrast is not None and abs(left_contrast - right_contrast) >= 2:
        richer = left if left_contrast > right_contrast else right
        delta = abs(left_contrast - right_contrast)
        findings.append(
            {
                "id": f"c{len(findings) + 1}",
                "severity": "info",
                "time_s": [0, 0],
                "code": "take.dynamics_contrast",
                "facts": {"name": _label(richer), "delta_db": round(delta, 1)},
                "text": (
                    f"У дубля «{_label(richer)}» контраст динамики больше на {delta:.1f} дБ. "
                    "Это сравнение громкостного рисунка, не общего качества."
                ),
            }
        )
    return {"confirmed": True, "deltas": deltas, "findings": findings, "left_id": left.get("id"), "right_id": right.get("id")}


def _match(left: list[dict], right: list[dict]) -> list[tuple[dict, dict]]:
    candidates = []
    for i, a in enumerate(left):
        for j, b in enumerate(right):
            overlap = min(a["end_s"], b["end_s"]) - max(a["start_s"], b["start_s"])
            if overlap > 0.02:
                candidates.append((overlap, i, j))
    candidates.sort(reverse=True)
    used_a, used_b = set(), set()
    pairs = []
    for _overlap, i, j in candidates:
        if i in used_a or j in used_b:
            continue
        used_a.add(i)
        used_b.add(j)
        pairs.append((left[i], right[j]))
    return pairs


def _contrast(doc: dict) -> float | None:
    phrases = doc.get("phrases") or []
    values = [phrase["contrast_db"] for phrase in phrases if phrase.get("contrast_db") is not None]
    if not values:
        return None
    return round(median(values), 2)


def _bridges(doc: dict) -> int:
    return sum(1 for finding in doc.get("findings") or [] if finding.get("code") == "register.bridge")


def _label(doc: dict) -> str:
    return (doc.get("source") or {}).get("name") or doc.get("id") or "дубль"
