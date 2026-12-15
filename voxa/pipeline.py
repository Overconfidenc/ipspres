"""Сборка одного документа Analysis. Модули не держат общего состояния."""

from __future__ import annotations

import uuid
from pathlib import Path

import numpy as np

from voxa.activity import label_activity, longest_run
from voxa.dynamics import measure as measure_dynamics
from voxa.ingest import inspect, load_audio, prepare_samples
from voxa.intonation import annotate as annotate_intonation
from voxa.keyest import estimate as estimate_key
from voxa.phrases import build as build_phrases
from voxa.phrases import grid as build_grid
from voxa.pitch import contour_rows, track
from voxa.profiles import Profile, get_profile
from voxa.report import compose
from voxa.segment import public_note, segment
from voxa.separate import separate
from voxa.summarize import no_voice_finding, summarize
from voxa.timbre import analyze as analyze_timbre
from voxa.util import Reject, SR
from voxa.vibrato import analyze as analyze_vibrato


def analyze_file(
    path: str | Path,
    profile: str = "pop",
    user_key: dict | None = None,
    reference: list[dict] | None = None,
    beats: list[float] | None = None,
    separation: str = "auto",
) -> dict:
    samples, name = load_audio(path)
    return analyze_samples(
        samples,
        SR,
        name=name,
        profile=profile,
        user_key=user_key,
        reference=reference,
        beats=beats,
        separation=separation,
    )


def analyze_samples(
    samples: np.ndarray,
    sr: int,
    name: str = "audio",
    profile: str = "pop",
    user_key: dict | None = None,
    reference: list[dict] | None = None,
    beats: list[float] | None = None,
    separation: str = "auto",
) -> dict:
    chosen = get_profile(profile)
    prepared = prepare_samples(samples, sr)
    try:
        audio = inspect(prepared, name)
    except Reject as exc:
        return _rejected(name,  len(prepared) / SR, chosen, exc)
    try:
        vocal, applied = separate(audio.samples, separation, audio.quality["likely_mix"])
    except Reject as exc:
        return _rejected(name, audio.duration_s, chosen, exc, audio.quality)
    audio.samples = vocal
    audio.quality["separation_applied"] = applied
    return _run(audio, chosen, user_key, reference, beats)


def _run(audio, profile: Profile, user_key, reference, beats) -> dict:
    labels, breaths = label_activity(audio.samples)
    frames = track(audio.samples, labels)
    notes = segment(frames)
    if longest_run(labels, "voiced") < 0.15 or not notes:
        return _empty_song(audio, profile, frames, breaths)
    analyze_vibrato(notes, frames)
    key = estimate_key(notes, user_key)
    music = annotate_intonation(notes, key, profile, reference)
    phrases = build_phrases(notes, breaths)
    envelope = measure_dynamics(audio.samples, phrases, labels)
    if beats is None and reference:
        beats = [item["start_s"] for item in reference]
    timing = build_grid(notes, beats)
    timbre = analyze_timbre(audio.samples, notes, phrases, envelope)
    summary = summarize(
        notes,
        phrases,
        key,
        profile,
        audio.quality,
        {"frames_voiced": sum(1 for frame in frames if frame.voiced)},
        music,
        timbre,
    )
    doc = _document(audio, profile, frames, key, notes, phrases, summary, timing)
    doc["report"] = compose(doc, summary["summary_ids"])
    doc["_vocal"] = audio.samples
    return doc


def _document(audio, profile, frames, key, notes, phrases, summary, timing) -> dict:
    doc = {
        "version": "0.1",
        "id": "an_" + uuid.uuid4().hex[:6],
        "source": {
            "name": audio.name,
            "duration_s": round(audio.duration_s, 3),
            "sample_rate_hz": SR,
            "quality": audio.quality,
        },
        "profile": profile.id,
        "pitch": {
            "frames_voiced": sum(1 for frame in frames if frame.voiced),
            "fallback_frames": sum(1 for frame in frames if frame.source == "fallback" and frame.voiced),
        },
        "contour": contour_rows(frames),
        "notes": [public_note(note) for note in notes],
        "phrases": [_public_phrase(phrase) for phrase in phrases],
        "findings": [item for item in summary["findings"] if item],
    }
    if key:
        doc["key"] = key
    if summary["range"]:
        doc["range"] = summary["range"]
    if summary["scores"]:
        doc["scores"] = summary["scores"]
    if timing:
        doc["timing"] = timing
    return doc


def _public_phrase(phrase: dict) -> dict:
    data = {
        "id": phrase["id"],
        "start_s": phrase["start_s"],
        "end_s": phrase["end_s"],
        "shape": phrase.get("shape"),
        "contrast_db": phrase.get("contrast_db"),
        "pillar_count": phrase.get("pillar_count", 0),
    }
    if phrase.get("worst_note_id") is not None:
        data["worst_note_id"] = phrase["worst_note_id"]
    return data


def _empty_song(audio, profile, frames, breaths) -> dict:
    del breaths
    doc = {
        "version": "0.1",
        "id": "an_" + uuid.uuid4().hex[:6],
        "source": {
            "name": audio.name,
            "duration_s": round(audio.duration_s, 3),
            "sample_rate_hz": SR,
            "quality": audio.quality,
        },
        "profile": profile.id,
        "pitch": {
            "frames_voiced": sum(1 for frame in frames if frame.voiced),
            "fallback_frames": 0,
        },
        "notes": [],
        "phrases": [],
        "findings": [no_voice_finding()],
    }
    doc["report"] = compose(doc, ["f1"])
    doc["_vocal"] = audio.samples
    return doc


def _rejected(name: str, duration: float, profile: Profile, exc: Reject, quality: dict | None = None) -> dict:
    doc = {
        "version": "0.1",
        "id": "an_" + uuid.uuid4().hex[:6],
        "source": {
            "name": name,
            "duration_s": round(max(0.0, duration), 3),
            "sample_rate_hz": SR,
            "quality": quality
            or {
                "clipped": False,
                "too_quiet": False,
                "noisy": False,
                "likely_mix": False,
                "separation_applied": False,
            },
        },
        "profile": profile.id,
        "notes": [],
        "phrases": [],
        "findings": [
            {
                "id": "f1",
                "severity": "main",
                "time_s": [0.0, 0.0],
                "code": exc.code,
                "facts": {},
                "text": exc.text,
            }
        ],
    }
    doc["report"] = compose(doc, ["f1"])
    return doc
