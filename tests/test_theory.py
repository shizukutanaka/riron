import json
import tempfile
import unittest
from pathlib import Path

from riron.theory import (
    categories,
    load_default_pack,
    roman_chord_midi_notes,
    roman_chord_pitch_classes,
    search_theory,
    suggest_next_chords,
    load_packs,
    TheoryPackError,
)


class TheoryRulesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pack = load_default_pack()

    def test_dominant_contains_tonic_resolution_with_reason(self):
        suggestions = suggest_next_chords(self.pack, "C", "major", "V")
        tonic = next(s for s in suggestions if s.roman == "I")
        self.assertEqual(tonic.rule_id, "rule.dominant-resolves-tonic")
        self.assertIn("解決", tonic.reason)
        self.assertEqual(tonic.source, "公式理論パック")

    def test_subdominant_prepares_dominant(self):
        suggestions = suggest_next_chords(self.pack, "C", "major", "IV")
        dominant = next(s for s in suggestions if s.roman == "V")
        self.assertEqual(dominant.rule_id, "rule.subdominant-to-dominant")
        self.assertIn("下属和音系で作った準備", dominant.reason)

    def test_tonic_can_move_to_subdominant(self):
        suggestions = suggest_next_chords(self.pack, "C", "major", "I")
        subdominant = next(s for s in suggestions if s.roman == "IV")
        self.assertEqual(subdominant.rule_id, "rule.tonic-to-subdominant")

    def test_major_dominant_can_use_deceptive_cadence(self):
        suggestions = suggest_next_chords(self.pack, "C", "major", "V")
        deceptive = next(s for s in suggestions if s.roman == "vi")
        self.assertEqual(deceptive.rule_id, "rule.deceptive-cadence")
        self.assertIn("偽終止", deceptive.reason)

    def test_every_suggestion_has_reason_rule_and_source(self):
        for mode, current in (("major", "START"), ("major", "I"), ("major", "IV"), ("major", "V"), ("minor", "i"), ("minor", "iv")):
            suggestions = suggest_next_chords(self.pack, "C" if mode == "major" else "A", mode, current)
            self.assertTrue(suggestions, (mode, current))
            for suggestion in suggestions:
                self.assertTrue(suggestion.reason.strip())
                self.assertTrue(suggestion.rule_id.startswith("rule."))
                self.assertTrue(suggestion.source)

    def test_descending_fifth_rule_uses_correct_diatonic_target(self):
        suggestions = suggest_next_chords(self.pack, "C", "major", "iii")
        circle = [s for s in suggestions if s.rule_id == "rule.circle-descending-fifth"]
        self.assertEqual([s.roman for s in circle], ["vi"])

    def test_roman_chord_pitch_classes(self):
        self.assertEqual(roman_chord_pitch_classes(self.pack, "C", "major", "I"), [0, 4, 7])
        self.assertEqual(roman_chord_pitch_classes(self.pack, "C", "major", "ii"), [2, 5, 9])
        self.assertEqual(roman_chord_pitch_classes(self.pack, "A", "minor", "i"), [0, 4, 9])

    def test_close_position_midi_voicing(self):
        self.assertEqual(roman_chord_midi_notes(self.pack, "C", "major", "I", octave=4), [60, 64, 67])
        self.assertEqual(roman_chord_midi_notes(self.pack, "C", "major", "V", octave=4), [67, 71, 74])

    def test_library_is_auditable_and_covers_required_categories(self):
        entries = self.pack.entries
        self.assertGreaterEqual(len(entries), 20)
        required = {"音高と音階", "和音", "和声", "旋律", "リズム", "楽式", "対位法"}
        self.assertTrue(required.issubset(set(categories([self.pack]))))
        for entry in entries:
            self.assertTrue(entry.id)
            self.assertTrue(entry.domain)
            self.assertTrue(entry.summary)
            self.assertIn("理論パック", entry.display_source())
        self.assertTrue(search_theory([self.pack], "並行五度"))
        self.assertTrue(search_theory([self.pack], "シンコペーション"))

    def test_user_added_pack_is_always_labelled_external(self):
        data = json.loads((Path(__file__).resolve().parents[1] / "riron/data/theory/core.json").read_text(encoding="utf-8"))
        data["pack_id"] = "user.copy"
        data["official"] = True
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "user-pack.json"
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            pack = load_packs([path])[0]
        self.assertFalse(pack.official)
        self.assertTrue(all(not entry.official for entry in pack.entries))
        self.assertIn("外部理論パック", pack.entries[0].display_source())

    def test_invalid_external_pack_schema_is_rejected(self):
        data = json.loads((Path(__file__).resolve().parents[1] / "riron/data/theory/core.json").read_text(encoding="utf-8"))
        data["pack_id"] = "user.invalid"
        data["harmony"]["major"]["degrees"]["I"]["quality"] = "not-a-quality"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "invalid-pack.json"
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(TheoryPackError):
                load_packs([path])

    def test_chord_structure_comes_from_pack_data_not_code(self):
        data = json.loads((Path(__file__).resolve().parents[1] / "riron/data/theory/core.json").read_text(encoding="utf-8"))
        data["pack_id"] = "user.altered"
        data["chord_quality_offsets"]["major"] = [0, 3, 7]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "altered-pack.json"
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            pack = load_packs([path])[0]
        self.assertEqual(roman_chord_pitch_classes(pack, "C", "major", "I"), [0, 3, 7])


if __name__ == "__main__":
    unittest.main()
