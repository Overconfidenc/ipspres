"""Текст отчёта собирается из уже измеренных фактов."""

from __future__ import annotations

from voxa.util import midi_name

_MODE = {"major": "мажор", "minor": "минор"}
_TONIC = {
    "C": "до",
    "C#": "до-диез",
    "D": "ре",
    "D#": "ми-бемоль",
    "E": "ми",
    "F": "фа",
    "F#": "фа-диез",
    "G": "соль",
    "G#": "соль-диез",
    "A": "ля",
    "A#": "ля-диез",
    "B": "си",
}


def compose(doc: dict, summary_ids: list[str]) -> dict:
    findings = doc.get("findings") or []
    by_id = {item["id"]: item for item in findings}
    caveats = [item["text"] for item in findings if str(item["code"]).startswith("quality.")]
    paragraphs = [_measured(doc), _main(findings), _ok(doc, findings)]
    paragraphs = [item for item in paragraphs if item]
    return {"caveats": caveats, "paragraphs": paragraphs[:3], "summary_ids": summary_ids, "by_id": list(by_id)}


def _measured(doc: dict) -> str:
    parts = []
    key = doc.get("key")
    if key:
        if key.get("mode") == "unknown":
            parts.append("Лад по этой записи не определён, высота сравнивается с ближайшим хроматическим тоном.")
        else:
            origin = "Угадан" if key.get("origin") == "estimated" else "Задан"
            tonic = _TONIC.get(key.get("tonic"), key.get("tonic"))
            mode = _MODE.get(key.get("mode"), key.get("mode"))
            parts.append(f"{origin} лад: {tonic} {mode}.")
    ranged = doc.get("range")
    if ranged:
        parts.append(f"Устойчивые ноты от {midi_name(ranged['low_midi'])} до {midi_name(ranged['high_midi'])}.")
    pillars = [note for note in doc.get("notes") or [] if note.get("role") == "pillar"]
    parts.append(f"Фраз: {len(doc.get('phrases') or [])}, опорных нот: {len(pillars)}.")
    scores = doc.get("scores") or {}
    if "index" in scores:
        parts.append(f"Индекс внутри допуска: {scores['index']}.")
    return " ".join(parts)


def _main(findings: list[dict]) -> str:
    main = next((item for item in findings if item.get("severity") == "main"), None)
    if main is None:
        return "Главного отклонения вне допуска нет."
    start, end = main["time_s"]
    if end > start:
        return f"С {start:.2f} по {end:.2f} с. {main['text']}"
    return main["text"]


def _ok(doc: dict, findings: list[dict]) -> str:
    scores = doc.get("scores") or {}
    parts = []
    pitch = scores.get("pitch")
    if pitch is not None and pitch >= 80:
        parts.append("Большая часть опорных нот по оси попадает в допуск.")
    elif pitch is not None:
        parts.append("Часть опорных нот выходит из допуска — они отмечены на ленте.")
    if any(item["code"] == "vibrato.measured" for item in findings):
        parts.append("Распознанное вибрато в оценку строя не входит: сравнивается его ось.")
    return " ".join(parts)
