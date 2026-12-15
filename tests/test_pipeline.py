"""Приёмка очередей A–D на синтетическом сигнале с известным ответом."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

import jsonschema

from voxa.midi import write_notes
from voxa.pipeline import analyze_samples
from voxa.synth import clean_high_phrase, scale, scenario_phrase, shifted_phrase, steady, strain_phrase, voice_over_guitar
from voxa.util import SR, midi_name

SCHEMA = json.loads((Path(__file__).resolve().parents[1] / "schema" / "analysis-0.1.json").read_text(encoding="utf-8"))


def run(samples, **kwargs):
    doc = analyze_samples(samples, SR, separation="off", **kwargs)
    doc.pop("_vocal", None)
    jsonschema.validate(doc, SCHEMA)
    return doc


class QueueATests(unittest.TestCase):
    def test_steady_a4_has_no_octave_jump(self):
        doc = run(steady(69, 1.2), name="a4.wav")
        pillars = [note for note in doc["notes"] if note["role"] == "pillar"]
        self.assertGreaterEqual(len(pillars), 1)
        self.assertTrue(all(note["name"] == "A4" for note in pillars))
        self.assertLess(abs(pillars[0]["start_s"] - 0.0), 0.08)
        self.assertLess(abs(pillars[0]["end_s"] - 1.2), 0.08)

    def test_scale_names_and_boundaries(self):
        audio, expected = scale(60, [0, 2, 4, 5, 7, 9, 11, 12], note_dur=0.4, gap=0.08)
        doc = run(audio, name="scale.wav")
        pillars = [note for note in doc["notes"] if note["role"] == "pillar"]
        matched = 0
        for target in expected:
            hit = any(
                note["name"] == target["name"] and abs(note["start_s"] - target["start"]) <= 0.08
                for note in pillars
            )
            matched += int(hit)
        self.assertGreaterEqual(matched / len(expected), 0.9)

    def test_silence_has_no_notes(self):
        import numpy as np

        doc = run(np.zeros(int(SR * 1.0), dtype="float32"), name="silence.wav")
        self.assertEqual(doc["notes"], [])
        self.assertEqual(doc["findings"][0]["code"], "pitch.none")

    def test_too_short_is_rejected(self):
        import numpy as np

        doc = run(np.zeros(int(SR * 0.2), dtype="float32"), name="short.wav")
        self.assertEqual(doc["findings"][0]["code"], "quality.too_short")
        self.assertEqual(len(doc["findings"]), 1)


class QueueBTests(unittest.TestCase):
    def test_shift_is_one_bias_not_a_list_of_complaints(self):
        doc = run(shifted_phrase(40), name="sharp.wav", profile="pop")
        mains = [item for item in doc["findings"] if item["severity"] == "main"]
        self.assertEqual(len(mains), 1)
        self.assertEqual(mains[0]["code"], "pitch.bias.sharp")
        self.assertGreaterEqual(mains[0]["facts"]["median_error_cents"], 15)
        per_note = [item for item in doc["findings"] if item["code"].startswith("pitch.note")]
        self.assertEqual(per_note, [])

    def test_given_key_is_marked(self):
        doc = run(steady(69, 1.0), name="a.wav", user_key={"tonic": "A", "mode": "minor"})
        self.assertEqual(doc["key"]["origin"], "given")
        self.assertEqual(doc["key"]["mode"], "minor")


class QueueCTests(unittest.TestCase):
    def test_scenario_decisions(self):
        doc = run(scenario_phrase(), name="scenario.wav", profile="pop")
        pillars = [note for note in doc["notes"] if note["role"] == "pillar"]
        ornaments = [note for note in doc["notes"] if note["role"] == "ornament"]
        self.assertGreaterEqual(len(pillars), 8)
        self.assertGreaterEqual(len(ornaments) + len(pillars), 10)
        vibrated = [note for note in pillars if note.get("vibrato") and note["vibrato"].get("has_vibrato")]
        self.assertTrue(vibrated, msg=json.dumps([note.get("vibrato") for note in pillars], ensure_ascii=False))
        self.assertTrue(all(note["intonation"]["status"] != "out" for note in vibrated))
        self.assertTrue(any(note["intonation"]["status"] == "expressive" for note in vibrated))
        scoops = [note for note in pillars if "scoop" in note["flags"]]
        self.assertTrue(scoops)
        self.assertTrue(any(note["intonation"]["status"] == "expressive" for note in scoops))
        main = next(item for item in doc["findings"] if item["severity"] == "main")
        self.assertEqual(main["code"], "pitch.interval.ascending")
        self.assertEqual(main["facts"]["interval"], "P5")
        self.assertGreaterEqual(main["facts"]["count"], 3)
        self.assertNotIn("tone.strain_cue", {item["code"] for item in doc["findings"]})
        self.assertIn("index", doc["scores"])
        self.assertGreaterEqual(len(doc["phrases"]), 2)
        self.assertTrue(any(item["code"] == "vibrato.measured" for item in doc["findings"]))


class QueueDTests(unittest.TestCase):
    def test_clean_high_note_is_not_strain(self):
        doc = run(clean_high_phrase(), name="clean-high.wav", profile="pop")
        self.assertNotIn("tone.strain_cue", {item["code"] for item in doc["findings"]})

    def test_noisy_flat_high_note_is_strain(self):
        doc = run(strain_phrase(), name="strain.wav", profile="pop")
        self.assertIn("tone.strain_cue", {item["code"] for item in doc["findings"]})
        strain = next(item for item in doc["findings"] if item["code"] == "tone.strain_cue")
        self.assertIn("hnr_db", strain["facts"])
        self.assertIn("медиане", strain["text"])

    def test_extra_midi_note_is_not_a_hundred_cent_miss(self):
        audio, expected = scale(69, [0, 2, 4, 7], note_dur=0.45, gap=0.1)
        # Эталон без второй ноты: она должна стать extra, а не ошибкой около 200 центов.
        reference = [
            {"start_s": item["start"], "end_s": item["end"], "midi": item["midi"]}
            for item in expected
            if item["midi"] != 71
        ]
        doc = run(audio, name="extra.wav", profile="strict", reference=reference)
        extras = [note for note in doc["notes"] if note.get("intonation", {}).get("status") == "extra"]
        self.assertTrue(extras)
        self.assertTrue(any(note["name"] == midi_name(71) for note in extras))
        self.assertTrue(any(item["code"] == "pitch.extra" for item in doc["findings"]))
        self.assertTrue(all(note.get("intonation", {}).get("error_cents") != 100 for note in extras))

    def test_missing_reference_note(self):
        audio, expected = scale(69, [0, 4, 7], note_dur=0.45, gap=0.1)
        reference = [{"start_s": item["start"], "end_s": item["end"], "midi": item["midi"]} for item in expected]
        reference.append({"start_s": expected[-1]["end"] + 0.15, "end_s": expected[-1]["end"] + 0.55, "midi": 81})
        doc = run(audio, name="missing.wav", reference=reference)
        self.assertTrue(any(item["code"] == "pitch.missing" for item in doc["findings"]))

    def test_louder_voice_not_guitar(self):
        doc = run(voice_over_guitar(), name="mix.wav", profile="pop")
        names = {note["name"] for note in doc["notes"] if note["role"] == "pillar"}
        self.assertIn("A4", names)
        self.assertNotIn("F#3", names)


class CompareTests(unittest.TestCase):
    def test_pitch_comparison_names_the_metric(self):
        from voxa.compare import compare

        left = run(shifted_phrase(0), name="take-a.wav")
        right = run(shifted_phrase(40), name="take-b.wav")
        result = compare(left, right)
        self.assertTrue(result["findings"])
        text = " ".join(item["text"] for item in result["findings"])
        self.assertIn("оси нот", text)
        self.assertNotIn("дубль лучше", text.lower())


if __name__ == "__main__":
    unittest.main()
