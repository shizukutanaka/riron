import json
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from riron.midi_io import MIDIError, read_midi, write_midi
from riron.model import Note, Project
from riron.synth import INSTRUMENTS, render_project, write_wav


def note_tuple(note):
    return (note.pitch, round(note.start, 6), round(note.duration, 6), note.velocity)


def project_note_tuples(project):
    return sorted(note_tuple(note) for track in project.tracks for note in track.notes)


class RoundTripTest(unittest.TestCase):
    def make_project(self):
        project = Project(name="roundtrip", tempo=100.0, time_signature=(3, 4), key_tonic="D", key_mode="minor")
        track = project.add_track("test", "soft_triangle")
        track.add_note(Note(pitch=60, start=0.0, duration=1.0, velocity=90))
        track.add_note(Note(pitch=64, start=1.5, duration=0.5, velocity=80))
        track.add_note(Note(pitch=67, start=2.0, duration=2.0, velocity=100))
        return project

    def test_project_save_load_roundtrip_notes_match(self):
        project = self.make_project()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.riron.json"
            project.save(path)
            loaded, warnings = Project.load(path)
        self.assertEqual(warnings, [])
        self.assertEqual(project_note_tuples(project), project_note_tuples(loaded))
        self.assertEqual(loaded.tempo, project.tempo)
        self.assertEqual(loaded.time_signature, project.time_signature)
        self.assertEqual((loaded.key_tonic, loaded.key_mode), (project.key_tonic, project.key_mode))

    def test_midi_write_read_roundtrip_notes_match(self):
        project = self.make_project()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.mid"
            write_midi(project, path)
            loaded = read_midi(path)
        self.assertEqual(project_note_tuples(project), project_note_tuples(loaded))
        self.assertAlmostEqual(loaded.tempo, project.tempo, places=4)
        self.assertEqual(loaded.time_signature, project.time_signature)
        self.assertEqual((loaded.key_tonic, loaded.key_mode), (project.key_tonic, project.key_mode))

    def test_wav_export_readback_format_and_nonzero_signal(self):
        project = self.make_project()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.wav"
            info = write_wav(project, path, sample_rate=22_050)
            with wave.open(str(path), "rb") as wav:
                self.assertEqual(wav.getnchannels(), 2)
                self.assertEqual(wav.getsampwidth(), 2)
                self.assertEqual(wav.getframerate(), 22_050)
                self.assertEqual(wav.getnframes(), info["frames"])
                raw = wav.readframes(2048)
            self.assertGreater(len(raw), 0)
            frames = render_project(project, sample_rate=22_050)
            self.assertGreater(float(np.max(np.abs(frames))), 0.01)
            self.assertLessEqual(float(np.max(np.abs(frames))), 1.0)


    def test_every_builtin_instrument_renders_finite_audio(self):
        for instrument in INSTRUMENTS:
            project = Project(name="instrument", tempo=120.0)
            track = project.add_track("test", instrument)
            track.add_note(Note(pitch=60, start=0.0, duration=0.25, velocity=100))
            frames = render_project(project, sample_rate=22_050)
            self.assertTrue(np.isfinite(frames).all(), instrument)
            self.assertGreater(float(np.max(np.abs(frames))), 0.001, instrument)

    def test_nonfinite_note_values_are_repaired(self):
        note = Note(pitch=60, start=float("inf"), duration=float("nan"), velocity=100).normalized()
        self.assertEqual(note.start, 0.0)
        self.assertEqual(note.duration, 1.0)
        data = Project(name="nonfinite").to_dict()
        data["tempo"] = float("inf")
        warnings = []
        loaded = Project.from_dict(data, warnings)
        self.assertEqual(loaded.tempo, 120.0)

    def test_excessively_long_project_is_rejected_before_large_allocation(self):
        project = Project(name="too-long", tempo=120.0)
        track = project.add_track("test", "sine_bass")
        track.add_note(Note(pitch=60, start=2_000_000.0, duration=1.0, velocity=100))
        with self.assertRaises(ValueError):
            render_project(project, sample_rate=22_050)

    def test_midi_rejects_zero_ppq_division(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.mid"
            header = b"MThd" + (6).to_bytes(4, "big") + (0).to_bytes(2, "big") + (1).to_bytes(2, "big") + (0).to_bytes(2, "big")
            track = b"MTrk" + (4).to_bytes(4, "big") + b"\x00\xff\x2f\x00"
            path.write_bytes(header + track)
            with self.assertRaises(MIDIError):
                read_midi(path)

    def test_midi_import_repairs_project_invariants(self):
        body = b"".join([
            b"\x00\xff\x51\x03" + (1).to_bytes(3, "big"),
            b"\x00\xff\x58\x04" + bytes([99, 7, 24, 8]),
            b"\x00\x90\x3c\x64",
            b"\x83\x60\x80\x3c\x40",
            b"\x00\xff\x2f\x00",
        ])
        header = b"MThd" + (6).to_bytes(4, "big") + (0).to_bytes(2, "big") + (1).to_bytes(2, "big") + (480).to_bytes(2, "big")
        warnings = []
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "out-of-range.mid"
            path.write_bytes(header + b"MTrk" + len(body).to_bytes(4, "big") + body)
            loaded = read_midi(path, warnings)
        self.assertEqual(loaded.tempo, 120.0)
        self.assertEqual(loaded.time_signature, (4, 4))
        self.assertEqual(project_note_tuples(loaded), [(60, 0.0, 1.0, 100)])
        self.assertTrue(any("テンポ" in warning for warning in warnings))
        self.assertTrue(any("拍子" in warning for warning in warnings))

    def test_project_repair_warns_instead_of_silent_failure(self):
        data = Project(name="broken").to_dict()
        data["tempo"] = 9999
        data["time_signature"] = {"numerator": 99, "denominator": 3}
        data["tracks"] = [{"name": "bad", "notes": [{"pitch": 999, "start": -2, "duration": 0, "velocity": 999}, "bad-note"]}]
        warnings = []
        loaded = Project.from_dict(data, warnings)
        self.assertEqual(loaded.tempo, 120.0)
        self.assertEqual(loaded.time_signature, (4, 4))
        self.assertEqual(len(loaded.tracks[0].notes), 1)
        self.assertGreaterEqual(len(warnings), 3)

    def test_project_file_is_plain_json_not_executable(self):
        project = self.make_project()
        encoded = json.dumps(project.to_dict(), ensure_ascii=False)
        decoded = json.loads(encoded)
        self.assertIsInstance(decoded, dict)
        self.assertNotIn("__proto__", encoded)
        self.assertNotIn("eval", encoded)


if __name__ == "__main__":
    unittest.main()
