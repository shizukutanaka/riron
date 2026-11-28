import unittest

import numpy as np

from riron.audio import NullPlayer
from riron.model import Note, Project


def make_project():
    project = Project(name="playback", tempo=120.0)
    track = project.add_track("test", "sine_bass")
    track.add_note(Note(pitch=60, start=0.0, duration=4.0, velocity=100))
    return project


class NullPlaybackTest(unittest.TestCase):
    def test_finite_playback_produces_audio_then_stops(self):
        player = NullPlayer(make_project(), sample_rate=22_050, block_size=256, loop=False)
        player.start()
        peak = 0.0
        steps = 0
        while player.playing and steps < 1000:
            peak = max(peak, float(np.max(np.abs(player.step()))))
            steps += 1
        self.assertGreater(peak, 0.01)
        self.assertFalse(player.playing)

    def test_looping_playback_wraps_and_continues(self):
        player = NullPlayer(make_project(), sample_rate=22_050, block_size=512, loop=True)
        player.start()
        blocks = [player.step() for _ in range(400)]
        self.assertTrue(player.playing)
        self.assertGreater(max(float(np.max(np.abs(block))) for block in blocks[-20:]), 0.001)
        self.assertLess(player.position_frame, player.total_frames + 512)


if __name__ == "__main__":
    unittest.main()
