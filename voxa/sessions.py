"""Папка сессии: исходник, vocal.wav и analysis.json."""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import soundfile as sf

from voxa.util import SR

ROOT = Path(__file__).resolve().parents[1] / "data" / "sessions"


def _dir(session_id: str) -> Path:
    if not session_id.startswith("an_") or not session_id[3:].isalnum():
        raise KeyError("Неизвестная сессия.")
    folder = ROOT / session_id
    if not folder.is_dir():
        raise KeyError("Сессия не найдена.")
    return folder


def save(doc: dict, samples: np.ndarray, original_name: str, original: bytes | None, alias: str) -> dict:
    ROOT.mkdir(parents=True, exist_ok=True)
    folder = ROOT / doc["id"]
    folder.mkdir(parents=True, exist_ok=True)
    sf.write(folder / "vocal.wav", np.asarray(samples, dtype=np.float32), SR, subtype="PCM_16")
    if original:
        suffix = Path(original_name).suffix.lower() or ".bin"
        if suffix not in {".wav", ".flac", ".mp3", ".m4a", ".ogg"}:
            suffix = ".bin"
        (folder / f"source{suffix}").write_bytes(original)
    meta = {
        "id": doc["id"],
        "alias": alias.strip() or "локально",
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "profile": doc.get("profile"),
        "source_name": original_name,
    }
    (folder / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    (folder / "analysis.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta


def listing() -> list[dict]:
    if not ROOT.exists():
        return []
    rows = []
    for folder in ROOT.iterdir():
        meta_path = folder / "meta.json"
        analysis_path = folder / "analysis.json"
        if not meta_path.exists() or not analysis_path.exists():
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        doc = json.loads(analysis_path.read_text(encoding="utf-8"))
        rows.append(
            {
                "id": meta["id"],
                "alias": meta.get("alias"),
                "created": meta.get("created"),
                "profile": meta.get("profile"),
                "source_name": meta.get("source_name"),
                "duration_s": (doc.get("source") or {}).get("duration_s"),
                "scores": doc.get("scores"),
                "range": doc.get("range"),
                "key": doc.get("key"),
            }
        )
    rows.sort(key=lambda item: item.get("created") or "", reverse=True)
    return rows


def load(session_id: str) -> dict:
    folder = _dir(session_id)
    doc = json.loads((folder / "analysis.json").read_text(encoding="utf-8"))
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    doc["session"] = meta
    return doc


def audio_path(session_id: str) -> Path:
    return _dir(session_id) / "vocal.wav"


def delete(session_id: str) -> None:
    shutil.rmtree(_dir(session_id))
