import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from riron.cli import build_demo_project, choose_progression
from riron.theory import load_default_pack


class SuccessScenarioTest(unittest.TestCase):
    def test_demo_progression_is_reasoned_functional_cycle(self):
        pack = load_default_pack()
        progression, audit = choose_progression(pack, "C", "major", 4)
        self.assertEqual(progression, ["I", "IV", "V", "I"])
        self.assertEqual(len(audit), 4)
        for item in audit:
            self.assertTrue(item["reason"])
            self.assertTrue(item["rule_id"].startswith("rule."))

    def test_first_success_scenario_reproduces_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [sys.executable, "-m", "riron.cli", "scenario", "--outdir", tmp],
                cwd=Path(__file__).resolve().parents[1],
                text=True,
                capture_output=True,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            result = json.loads(proc.stdout)
            self.assertTrue(result["ok"])
            self.assertEqual(result["progression"], ["I", "IV", "V", "I"])
            self.assertGreater(result["playback"]["peak"], 0.01)
            self.assertEqual(result["project_roundtrip_notes"], result["midi_roundtrip_notes"])
            self.assertEqual(result["wav_read_back"]["sample_rate"], 44100)
            self.assertLess(result["elapsed_seconds"], 30)
            self.assertTrue(Path(result["wav"]).exists())
            self.assertTrue(Path(result["midi"]).exists())
            self.assertTrue(Path(result["project"]).exists())


if __name__ == "__main__":
    unittest.main()
