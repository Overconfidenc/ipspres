"""Чтение и запись простых MIDI-файлов с нотами. Один темп на файл."""

from __future__ import annotations

import struct
from pathlib import Path


def read_notes(path: str | Path) -> list[dict]:
    data = Path(path).read_bytes()
    if data[:4] != b"MThd":
        raise ValueError("Файл не похож на MIDI.")
    header_len = int.from_bytes(data[4:8], "big")
    fmt, ntrks, division = struct.unpack(">HHH", data[8:14])
    if division & 0x8000:
        raise ValueError("MIDI с сеткой SMPTE не поддерживается.")
    if fmt not in {0, 1}:
        raise ValueError("Поддерживаются MIDI формата 0 и 1.")
    pos = 8 + header_len
    timeline: list[tuple[int, str, int, int]] = []
    for _track in range(ntrks):
        if data[pos : pos + 4] != b"MTrk":
            raise ValueError("В MIDI повреждена дорожка.")
        length = int.from_bytes(data[pos + 4 : pos + 8], "big")
        pos += 8
        end = pos + length
        tick = 0
        running = None
        while pos < end:
            delta, pos = _var(data, pos)
            tick += delta
            if pos >= end:
                break
            status = data[pos]
            if status < 0x80:
                if running is None:
                    break
                status = running
            else:
                pos += 1
                if status < 0xF0:
                    running = status
                else:
                    running = None
            if status == 0xFF:
                if pos >= end:
                    break
                meta = data[pos]
                pos += 1
                length_meta, pos = _var(data, pos)
                payload = data[pos : pos + length_meta]
                pos += length_meta
                if meta == 0x51 and len(payload) == 3:
                    timeline.append((tick, "tempo", int.from_bytes(payload, "big"), 0))
                running = None
            elif status in {0xF0, 0xF7}:
                length_syx, pos = _var(data, pos)
                pos += length_syx
                running = None
            else:
                kind = status & 0xF0
                size = 1 if kind in {0xC0, 0xD0} else 2
                payload = data[pos : pos + size]
                pos += size
                if kind in {0x80, 0x90} and len(payload) == 2:
                    timeline.append((tick, "note", payload[0], payload[1] if kind == 0x90 else 0))
                    if kind == 0x80:
                        timeline[-1] = (tick, "off", payload[0], 0)
        pos = end
    timeline.sort(key=lambda item: (item[0], 0 if item[1] == "tempo" else 1))
    tempo = 500000
    last_tick = 0
    seconds = 0.0
    pending: dict[int, list[float]] = {}
    notes: list[dict] = []

    def advance(tick: int) -> float:
        nonlocal last_tick, seconds, tempo
        seconds += (tick - last_tick) * tempo / 1_000_000 / division
        last_tick = tick
        return seconds

    for tick, kind, a, b in timeline:
        now = advance(tick)
        if kind == "tempo":
            tempo = a
        elif kind == "note" and b > 0:
            pending.setdefault(a, []).append(now)
        elif kind in {"note", "off"}:
            stack = pending.get(a) or []
            if stack:
                start = stack.pop(0)
                if now > start:
                    notes.append({"start_s": round(start, 4), "end_s": round(now, 4), "midi": int(a)})
    notes.sort(key=lambda note: note["start_s"])
    return notes


def write_notes(path: str | Path, notes: list[dict], bpm: float = 120) -> None:
    division = 480
    tempo = int(60_000_000 / bpm)
    events: list[tuple[int, bytes]] = [(0, b"\xff\x51\x03" + tempo.to_bytes(3, "big"))]
    for note in notes:
        on = _ticks(note["start_s"], bpm, division)
        off = max(on + 1, _ticks(note["end_s"], bpm, division))
        midi = int(round(note["midi"])) & 0x7F
        events.append((on, bytes([0x90, midi, 0x60])))
        events.append((off, bytes([0x80, midi, 0x00])))
    events.sort(key=lambda item: item[0])
    track = bytearray()
    last = 0
    for tick, payload in events:
        track += _var_bytes(tick - last)
        track += payload
        last = tick
    track += _var_bytes(0)
    track += b"\xff\x2f\x00"
    header = b"MThd" + struct.pack(">IHHH", 6, 0, 1, division)
    body = b"MTrk" + struct.pack(">I", len(track)) + bytes(track)
    Path(path).write_bytes(header + body)


def _ticks(seconds: float, bpm: float, division: int) -> int:
    return int(round(seconds * bpm / 60.0 * division))


def _var(data: bytes, pos: int) -> tuple[int, int]:
    value = 0
    while True:
        byte = data[pos]
        pos += 1
        value = (value << 7) | (byte & 0x7F)
        if not byte & 0x80:
            return value, pos


def _var_bytes(value: int) -> bytes:
    buffer = [value & 0x7F]
    value >>= 7
    while value:
        buffer.append((value & 0x7F) | 0x80)
        value >>= 7
    return bytes(reversed(buffer))
