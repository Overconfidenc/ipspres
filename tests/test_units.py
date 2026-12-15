"""Проверки решений на готовом контуре, без микрофона и без pYIN."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from voxa.intonation import annotate
from voxa.keyest import estimate
from voxa.midi import read_notes, write_notes
from voxa.pitch import PitchFrame, _fix_octave_runs
from voxa.profiles import get_profile
from voxa.segment import Note, segment
from voxa.util import HOP_S, midi_to_hz
from voxa.vibrato import measure


def frames_of(pieces: list[tuple[float | None, float]]) -> list[PitchFrame]:
    built: list[PitchFrame] = []
    clock = 0.0
    for midi, dur in pieces:
        count = max(1, int(round(dur / HOP_S)))
        for _ in range(count):
            freq = None if midi is None else midi_to_hz(midi)
            built.append(PitchFrame(round(clock, 4), freq, 0.9 if midi is not None else 0.0, midi is not None))
            clock += HOP_S
    return built


def vibrato_midi(center: float, dur: float, rate: float, extent: float) -> list[float]:
    count = max(1, int(round(dur / HOP_S)))
    midis = []
    for index in range(count):
        t = index * HOP_S
        midis.append(center + (extent / 100.0) * __import__("math").sin(2 * __import__("math").pi * rate * t))
    return midis


class OctaveTests(unittest.TestCase):
    def test_single_frame_octave_is_pulled_back(self):
        frames = frames_of([(69, 0.2), (81, HOP_S * 1.1), (69, 0.2)])
        _fix_octave_runs(frames)
        mids = [round(frame.f0_hz) for frame in frames if frame.f0_hz]
        self.assertTrue(all(abs(freq - midi_to_hz(69)) < 5 for freq in mids))

    def test_long_octave_jump_stays(self):
        frames = frames_of([(69, 0.2), (81, 0.2), (69, 0.2)])
        before = [frame.f0_hz for frame in frames]
        _fix_octave_runs(frames)
        after = [frame.f0_hz for frame in frames]
        self.assertEqual(before, after)


class SegmentTests(unittest.TestCase):
    def test_two_pitches_split_and_ornament_is_short(self):
        notes = segment(frames_of([(69, 0.4), (None, 0.06), (76, 0.08), (None, 0.06), (69, 0.4)]))
        roles = [note.role for note in notes]
        self.assertEqual(roles, ["pillar", "ornament", "pillar"])
        self.assertEqual(notes[0].name, "A4")
        self.assertEqual(notes[1].name, "E5")

    def test_scoop_stays_inside_the_note(self):
        pieces: list[tuple[float | None, float]] = []
        glide_steps = int(0.09 / HOP_S)
        for index in range(glide_steps):
            cents = -70 * (1 - index / max(1, glide_steps - 1))
            pieces.append((69 + cents / 100.0, HOP_S))
        pieces.append((69, 0.45))
        notes = segment(frames_of(pieces))
        self.assertEqual(len(notes), 1)
        self.assertIn("scoop", notes[0].flags)
        self.assertLessEqual(notes[0].scoop_ms or 999, 120)
        self.assertAlmostEqual(notes[0].midi_center, 69, delta=0.15)


class VibratoTests(unittest.TestCase):
    def test_axis_not_the_extreme(self):
        midis = vibrato_midi(64, 1.1, 5.4, 35)
        measured = measure(midis)
        self.assertIsNotNone(measured)
        self.assertTrue(measured["has_vibrato"])
        self.assertAlmostEqual(measured["rate_hz"], 5.4, delta=0.35)
        self.assertAlmostEqual(measured["extent_cents"], 35, delta=8)
        self.assertAlmostEqual(measured["axis_midi"], 64, delta=0.08)
        self.assertLess(measured["residual_cents"], 12)


class KeyTests(unittest.TestCase):
    def _pillars(self, midis: list[float]) -> list[Note]:
        notes = []
        for index, midi in enumerate(midis, start=1):
            notes.append(
                Note(
                    id=index,
                    start_s=index * 0.5,
                    end_s=index * 0.5 + 0.4,
                    midi_center=midi,
                    cents_off_equal=0,
                    stability_cents=2,
                    confidence=0.9,
                    role="pillar",
                )
            )
        return notes

    def test_a_minor_triad(self):
        key = estimate(self._pillars([57, 60, 64, 69, 64, 60, 57]))
        self.assertEqual(key["tonic"], "A")
        self.assertEqual(key["mode"], "minor")
        self.assertEqual(key["origin"], "estimated")

    def test_user_key_replaces_estimate(self):
        key = estimate(self._pillars([60, 64, 67]), {"tonic": "D", "mode": "major"})
        self.assertEqual(key["origin"], "given")
        self.assertEqual(key["tonic"], "D")
        self.assertEqual(key["mode"], "major")

    def test_wandering_third_is_unknown(self):
        key = estimate(self._pillars([57, 60, 61, 64, 69, 60, 61]))
        self.assertEqual(key["mode"], "unknown")


class IntonationTests(unittest.TestCase):
    def test_bias_is_one_finding_source(self):
        notes = segment(frames_of([(69.4, 0.4), (None, 0.06), (71.4, 0.4), (None, 0.06), (72.4, 0.4), (None, 0.06), (74.4, 0.4)]))
        # 0.4 semitone = 40 cents.
        key = {"tonic": "C", "mode": "major", "origin": "given", "confidence": 1}
        music = annotate(notes, key, get_profile("pop"))
        self.assertEqual(music["bias"]["sign"], "sharp")
        self.assertGreaterEqual(music["bias"]["median_error_cents"], 15)
        self.assertTrue(all(note.intonation["status"] != "out" for note in notes if note.role == "pillar"))

    def test_vibrato_axis_is_expressive_not_out(self):
        midis = vibrato_midi(64, 1.0, 5.4, 35)
        pieces = [(midi, HOP_S) for midi in midis]
        notes = segment(frames_of(pieces))
        from voxa.vibrato import analyze

        analyze(notes, frames_of(pieces))
        annotate(notes, {"tonic": "E", "mode": "major", "origin": "given", "confidence": 1}, get_profile("pop"))
        pillar = next(note for note in notes if note.role == "pillar")
        self.assertTrue(pillar.vibrato["has_vibrato"])
        self.assertNotEqual(pillar.intonation["status"], "out")
        self.assertEqual(pillar.intonation["status"], "expressive")
        self.assertLess(abs(pillar.intonation["error_cents"]), 15)


class MidiTests(unittest.TestCase):
    def test_roundtrip(self):
        notes = [
            {"start_s": 0.0, "end_s": 0.4, "midi": 69},
            {"start_s": 0.5, "end_s": 0.9, "midi": 76},
        ]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "ref.mid"
            write_notes(path, notes)
            read = read_notes(path)
        self.assertEqual([item["midi"] for item in read], [69, 76])
        self.assertAlmostEqual(read[1]["start_s"], 0.5, delta=0.02)


if __name__ == "__main__":
    unittest.main()
