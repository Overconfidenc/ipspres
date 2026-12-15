"""Сводка: одно главное замечание и показатели «внутри допуска»."""

from __future__ import annotations

from voxa.profiles import Profile
from voxa.segment import Note
from voxa.util import clamp, median, midi_name

_FAMILY = {
    "pitch.bias.sharp": "pitch",
    "pitch.bias.flat": "pitch",
    "pitch.interval.ascending": "pitch",
    "pitch.interval.descending": "pitch",
    "pitch.unstable": "pitch",
    "pitch.extra": "pitch",
    "pitch.missing": "pitch",
    "vibrato.wide": "pitch",
    "vibrato.uneven": "pitch",
    "attack.scoop_long": "pitch",
    "register.bridge": "register",
    "tone.strain_cue": "timbre",
}
_RANK = {"pitch": 4, "register": 3, "dynamics": 2, "timbre": 1}
_INTERVAL_RU = {
    "m2": ("малая секунда", "f"),
    "M2": ("большая секунда", "f"),
    "m3": ("малая терция", "f"),
    "M3": ("большая терция", "f"),
    "P4": ("кварта", "f"),
    "TT": ("тритон", "m"),
    "P5": ("квинта", "f"),
    "m6": ("малая секста", "f"),
    "M6": ("большая секста", "f"),
    "m7": ("малая септима", "f"),
    "M7": ("большая септима", "f"),
    "P8": ("октава", "f"),
}


def summarize(
    notes: list[Note],
    phrases: list[dict],
    key: dict | None,
    profile: Profile,
    quality: dict,
    pitch_meta: dict,
    music: dict,
    timbre: dict,
) -> dict:
    del pitch_meta
    candidates = []
    candidates.extend(_pitch_candidates(notes, profile, music))
    candidates.extend(_gesture_candidates(notes, profile))
    candidates.extend(_timbre_candidates(timbre))
    timbre_blocked = bool(
        quality.get("noisy")
        or quality.get("separation_applied")
        or (quality.get("likely_mix") and not quality.get("separation_applied"))
    )
    musical = [item for item in candidates if _FAMILY.get(item["code"], "info") != "info"]
    for item in musical:
        family = _FAMILY[item["code"]]
        if timbre_blocked and family == "timbre":
            item["blocked"] = True
    open_items = [item for item in musical if not item.get("blocked")]
    open_items.sort(key=lambda item: (item["penalty"], _RANK.get(_FAMILY[item["code"]], 0)), reverse=True)
    findings = []
    if open_items:
        main = open_items[0]
        findings.append(_finding(main, "main", len(findings) + 1))
        for item in open_items[1:]:
            findings.append(_finding(item, "notice", len(findings) + 1))
    for item in musical:
        if item.get("blocked"):
            findings.append(_finding(item, "notice", len(findings) + 1))
    for item in _info_candidates(notes, profile):
        findings.append(_finding(item, "info", len(findings) + 1))
    for item in _quality_findings(quality):
        findings.append(_finding(item, "notice", len(findings) + 1))
    for item in _phrase_notices(phrases, profile):
        findings.append(_finding(item, "notice", len(findings) + 1))

    scores = _scores(notes, phrases, profile)
    ranged = _range(notes)
    summary_ids = _summary_ids(findings)
    return {
        "findings": findings,
        "scores": scores,
        "range": ranged,
        "summary_ids": summary_ids,
    }


def no_voice_finding() -> dict:
    return {
        "id": "f1",
        "severity": "main",
        "time_s": [0.0, 0.0],
        "code": "pitch.none",
        "facts": {},
        "text": "Пения не обнаружено: нет озвученного участка длиннее 150 мс.",
    }


def _finding(item: dict, severity: str, number: int) -> dict:
    text = item.get("text")
    if not text:
        return None  # type: ignore[return-value]
    return {
        "id": f"f{number}",
        "severity": severity,
        "time_s": [round(float(item["start_s"]), 3), round(float(item["end_s"]), 3)],
        "code": item["code"],
        "facts": item.get("facts") or {},
        "text": text,
    }


def _pitch_candidates(notes: list[Note], profile: Profile, music: dict) -> list[dict]:
    found = []
    pillars = _pillars(notes)
    bias = music.get("bias")
    if bias:
        sign = bias["sign"]
        found.append(
            {
                "code": f"pitch.bias.{sign}",
                "start_s": bias["start_s"],
                "end_s": bias["end_s"],
                "penalty": abs(bias["median_error_cents"] - (15 if sign == "sharp" else -15)) / profile.good_cents,
                "facts": {
                    "median_error_cents": bias["median_error_cents"],
                    "same_sign_count": bias["same_sign_count"],
                    "note_count": bias["note_count"],
                },
                "text": (
                    "Опорные ноты систематически выше цели: медиана "
                    f"{bias['median_error_cents']:+.0f} центов, тот же знак у {bias['same_sign_count']} из {bias['note_count']}."
                    if sign == "sharp"
                    else "Опорные ноты систематически ниже цели: медиана "
                    f"{bias['median_error_cents']:+.0f} центов, тот же знак у {bias['same_sign_count']} из {bias['note_count']}."
                ),
            }
        )
    for interval in music.get("intervals") or []:
        if interval["count"] < 3:
            continue
        name, gender = _INTERVAL_RU.get(interval["interval"], (interval["interval"], "m"))
        heading = "Восходящая" if interval["direction"] == "ascending" else "Нисходящая"
        if gender == "m":
            heading = "Восходящий" if interval["direction"] == "ascending" else "Нисходящий"
        side = "выше" if interval["median_error_cents"] > 0 else "ниже"
        magnitude = max(0.0, abs(interval["median_error_cents"]) - profile.good_cents) / profile.good_cents
        coverage = interval["count"] / max(1, len(pillars))
        found.append(
            {
                "code": f"pitch.interval.{interval['direction']}",
                "start_s": interval["start_s"],
                "end_s": interval["end_s"],
                "penalty": magnitude * max(coverage, 0.35) * 0.9,
                "facts": {
                    "interval": interval["interval"],
                    "median_error_cents": interval["median_error_cents"],
                    "count": interval["count"],
                },
                "text": (
                    f"{heading} {name} {_times(interval['count'])} оказывается {side} цели, "
                    f"медиана ухода {interval['median_error_cents']:+.0f} центов."
                ),
            }
        )
    unstable = [
        note
        for note in pillars
        if not (note.vibrato and note.vibrato.get("has_vibrato")) and note.stability_cents > profile.good_cents
    ]
    if unstable:
        spread = median([note.stability_cents for note in unstable])
        found.append(
            {
                "code": "pitch.unstable",
                "start_s": unstable[0].start_s,
                "end_s": unstable[-1].end_s,
                "penalty": ((spread - profile.good_cents) / profile.good_cents) * (len(unstable) / max(1, len(pillars))),
                "facts": {
                    "median_stability_cents": round(spread, 1),
                    "count": len(unstable),
                    "limit_cents": profile.good_cents,
                },
                "text": (
                    f"Середина {len(unstable)} опорных нот качается без периодического вибрато: "
                    f"медианный разброс {spread:.0f} центов при допуске {profile.good_cents:.0f}."
                ),
            }
        )
    for note in notes:
        if note.intonation and note.intonation.get("status") == "extra":
            found.append(
                {
                    "code": "pitch.extra",
                    "start_s": note.start_s,
                    "end_s": note.end_s,
                    "penalty": 0.35,
                    "facts": {"name": note.name},
                    "text": f"Лишняя нота {note.name} не совпала с эталоном. Это не фальшь в центах, а нота, которой в эталоне нет.",
                }
            )
    for ref in music.get("missing") or []:
        found.append(
            {
                "code": "pitch.missing",
                "start_s": ref["start_s"],
                "end_s": ref["end_s"],
                "penalty": 0.35,
                "facts": {"name": midi_name(ref["midi"])},
                "text": f"В эталоне есть нота {midi_name(ref['midi'])}, в записи её нет.",
            }
        )
    return found


def _gesture_candidates(notes: list[Note], profile: Profile) -> list[dict]:
    found = []
    for note in notes:
        if note.vibrato and note.vibrato.get("has_vibrato") and profile.vibrato_extent:
            low, high = profile.vibrato_extent
            extent = note.vibrato["extent_cents"]
            if extent > high:
                found.append(
                    {
                        "code": "vibrato.wide",
                        "start_s": note.start_s,
                        "end_s": note.end_s,
                        "penalty": (extent - high) / high,
                        "facts": {"extent_cents": extent, "limit_cents": high, "name": note.name},
                        "text": (
                            f"Вибрато на {note.name} шире коридора профиля: размах ±{extent:.0f} центов "
                            f"при верхнем пределе {high:.0f}."
                        ),
                    }
                )
        if note.vibrato and note.vibrato.get("uneven"):
            found.append(
                {
                    "code": "vibrato.uneven",
                    "start_s": note.start_s,
                    "end_s": note.end_s,
                    "penalty": 0.4,
                    "facts": {
                        "regularity": note.vibrato["regularity"],
                        "rate_hz": note.vibrato["rate_hz"],
                    },
                    "text": (
                        f"Скорость вибрато плавает: регулярность {note.vibrato['regularity']:.2f} "
                        f"при частоте около {note.vibrato['rate_hz']:.1f} Гц."
                    ),
                }
            )
        if "scoop" in note.flags and note.scoop_ms is not None and note.scoop_ms > profile.scoop_ms:
            found.append(
                {
                    "code": "attack.scoop_long",
                    "start_s": note.start_s,
                    "end_s": note.end_s,
                    "penalty": (note.scoop_ms - profile.scoop_ms) / profile.scoop_ms,
                    "facts": {"scoop_ms": note.scoop_ms, "limit_ms": profile.scoop_ms, "name": note.name},
                    "text": (
                        f"Подъезд к {note.name} длится {note.scoop_ms:.0f} мс при допуске профиля {profile.scoop_ms:.0f} мс."
                    ),
                }
            )
    return found


def _timbre_candidates(timbre: dict) -> list[dict]:
    found = []
    for bridge in timbre.get("bridges") or []:
        found.append(
            {
                "code": "register.bridge",
                "start_s": bridge["start_s"],
                "end_s": bridge["end_s"],
                "penalty": 0.55,
                "facts": {"name_a": bridge["name_a"], "name_b": bridge["name_b"]},
                "text": (
                    f"Между {bridge['name_a']} и {bridge['name_b']} тембр регистра меняется скачком. "
                    "Похоже на переход, а не на случайную фальшь."
                ),
            }
        )
    for item in timbre.get("strain") or []:
        found.append(
            {
                "code": "tone.strain_cue",
                "start_s": item["start_s"],
                "end_s": item["end_s"],
                "penalty": 0.5,
                "facts": {
                    "hnr_db": item["hnr_db"],
                    "median_hnr_db": item["median_hnr_db"],
                    "name": item["name"],
                },
                "text": (
                    f"На {item['name']} звук шумнее и площе вашего среднего в этой записи: "
                    f"отношение гармоник к шуму {item['hnr_db']:.1f} дБ при медиане {item['median_hnr_db']:.1f} дБ. "
                    "Это акустическое сравнение, не заключение о связках."
                ),
            }
        )
    return found


def _info_candidates(notes: list[Note], profile: Profile) -> list[dict]:
    found = []
    if not profile.vibrato_extent:
        return found
    low, high = profile.vibrato_extent
    for note in notes:
        if not note.vibrato or not note.vibrato.get("has_vibrato"):
            continue
        extent = note.vibrato["extent_cents"]
        if low <= extent <= high:
            found.append(
                {
                    "code": "vibrato.measured",
                    "start_s": note.start_s,
                    "end_s": note.end_s,
                    "facts": {
                        "name": note.name,
                        "rate_hz": note.vibrato["rate_hz"],
                        "extent_cents": extent,
                        "extent_full_cents": note.vibrato["extent_full_cents"],
                    },
                    "text": (
                        f"На {note.name} вибрато {note.vibrato['rate_hz']:.1f} Гц, "
                        f"размах ±{extent:.0f} центов (полный {note.vibrato['extent_full_cents']:.0f}). "
                        "Ось колебания, а не края, сравнивается со строем."
                    ),
                }
            )
            break
    return found


def _quality_findings(quality: dict) -> list[dict]:
    found = []
    if quality.get("clipped"):
        found.append(_quality("quality.clipped", "В записи есть клиппинг: пики упёрлись в потолок. Высота на этих местах менее надёжна."))
    if quality.get("too_quiet"):
        found.append(_quality("quality.too_quiet", "Сигнал тише −24 dBFS. Разбор возможен, но тихие атаки могут потеряться."))
    if quality.get("noisy"):
        found.append(_quality("quality.noisy", "На паузах высокий шум. Тембровые замечания не ставятся главными."))
    if quality.get("likely_mix") and not quality.get("separation_applied"):
        found.append(
            _quality(
                "quality.unreliable_mix",
                "В записи слышен аккомпанемент, отделить голос не удалось. Строй и тембр на таком миксе менее надёжны.",
            )
        )
    return found


def _quality(code: str, text: str) -> dict:
    return {"code": code, "start_s": 0.0, "end_s": 0.0, "facts": {}, "text": text, "penalty": 0.0}


def _phrase_notices(phrases: list[dict], profile: Profile) -> list[dict]:
    if not profile.flat_phrase_notice:
        return []
    found = []
    for phrase in phrases:
        duration = phrase["end_s"] - phrase["start_s"]
        if phrase.get("shape") == "flat" and duration >= 1.5:
            found.append(
                {
                    "code": "phrase.flat",
                    "start_s": phrase["start_s"],
                    "end_s": phrase["end_s"],
                    "facts": {"contrast_db": phrase.get("contrast_db"), "duration_s": round(duration, 2)},
                    "text": (
                        f"Фраза длится {duration:.1f} с и не складывается в нарастание, спад или волну "
                        f"(контраст {phrase.get('contrast_db')} дБ)."
                    ),
                }
            )
    return found


def _scores(notes: list[Note], phrases: list[dict], profile: Profile) -> dict | None:
    pillars = _pillars(notes)
    if not pillars:
        return None
    total = sum(note.duration_s for note in pillars) or 1.0
    good = sum(
        note.duration_s
        for note in pillars
        if note.intonation and note.intonation.get("status") in {"in", "expressive"}
    )
    pitch = 100.0 * good / total
    spread = median([note.stability_cents for note in pillars])
    stability = 100.0 * profile.good_cents / (profile.good_cents + spread)
    gesture_good = 0.0
    for note in pillars:
        ok = True
        if note.vibrato and note.vibrato.get("has_vibrato") and profile.vibrato_extent:
            low, high = profile.vibrato_extent
            if not (low <= note.vibrato["extent_cents"] <= high):
                ok = False
        elif profile.vibrato_expected_ms and note.duration_s * 1000 >= profile.vibrato_expected_ms:
            if not (note.vibrato and note.vibrato.get("has_vibrato")):
                ok = False
        if "scoop" in note.flags and note.scoop_ms is not None and note.scoop_ms > profile.scoop_ms:
            ok = False
        if ok:
            gesture_good += note.duration_s
    gesture = 100.0 * gesture_good / total
    if phrases:
        ok_phrases = 0
        for phrase in phrases:
            if _phrase_ok(phrase, notes):
                ok_phrases += 1
        phrase_score = 100.0 * ok_phrases / len(phrases)
    else:
        phrase_score = 100.0
    weights = profile.weights
    scores = {
        "pitch": int(round(clamp(pitch, 0, 100))),
        "stability": int(round(clamp(stability, 0, 100))),
        "gesture": int(round(clamp(gesture, 0, 100))),
        "phrase": int(round(clamp(phrase_score, 0, 100))),
    }
    if len(pillars) >= 4:
        index = (
            weights[0] * scores["pitch"]
            + weights[1] * scores["stability"]
            + weights[2] * scores["gesture"]
            + weights[3] * scores["phrase"]
        )
        scores["index"] = int(round(index))
    return scores


def _phrase_ok(phrase: dict, notes: list[Note]) -> bool:
    if phrase.get("shape") == "broken":
        return False
    start, end = phrase["start_s"], phrase["end_s"]
    last = start + (end - start) * (2 / 3)
    by_id = {note.id: note for note in notes}
    for note_id in phrase.get("note_ids") or []:
        note = by_id.get(note_id)
        if note is None or note.role != "pillar" or note.start_s < last:
            continue
        status = (note.intonation or {}).get("status")
        if status == "out" or "break" in note.flags:
            return False
    return True


def _range(notes: list[Note]) -> dict | None:
    pillars = _pillars(notes)
    if not pillars:
        return None
    midis = [note.midi_center for note in pillars]
    comfortable = [
        note.midi_center
        for note in pillars
        if note.intonation
        and note.intonation.get("status") in {"in", "expressive"}
        and note.stability_cents <= 30
    ]
    data = {"low_midi": int(round(min(midis))), "high_midi": int(round(max(midis)))}
    if comfortable:
        data["comfortable_midi"] = [int(round(min(comfortable))), int(round(max(comfortable)))]
    return data


def _summary_ids(findings: list[dict]) -> list[str]:
    ordered = [item for item in findings if not str(item["code"]).startswith("quality.")]
    return [item["id"] for item in ordered[:3]]


def _pillars(notes: list[Note]) -> list[Note]:
    return [
        note
        for note in notes
        if note.role == "pillar" and note.intonation and note.intonation.get("weight", 0) > 0
    ]


def _times(count: int) -> str:
    if count == 2:
        return "дважды"
    if count == 3:
        return "трижды"
    return f"{count} раз"
