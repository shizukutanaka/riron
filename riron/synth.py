from __future__ import annotations

import wave
from pathlib import Path
from typing import Any

import numpy as np

from .model import Project


MAX_RENDER_SECONDS = 600.0
TABLE_SIZE = 2048
_TABLE_CACHE: dict[tuple[str, float, int | None], np.ndarray] = {}


def _wavetable(kind: str, brightness: float = 0.6, harmonic_limit: int | None = None) -> np.ndarray:
    key = (kind, round(brightness, 3), harmonic_limit)
    cached = _TABLE_CACHE.get(key)
    if cached is not None:
        return cached
    u = 2.0 * np.pi * np.arange(TABLE_SIZE, dtype=np.float64) / TABLE_SIZE
    if kind == "sine":
        table = np.sin(u)
    elif kind == "square":
        table = np.sign(np.sin(u))
    elif kind == "triangle":
        table = (2.0 / np.pi) * np.arcsin(np.sin(u))
    elif kind == "additive":
        table = np.sin(u).copy()
        for harmonic, amp in ((2, 0.32), (3, 0.18), (4, 0.09), (5, 0.045)):
            table += amp * np.sin(u * harmonic)
        table /= 1.6
    else:
        table = np.zeros(TABLE_SIZE, dtype=np.float64)
        harmonic_count = harmonic_limit if harmonic_limit is not None else max(3, int(4 + brightness * 12))
        for harmonic in range(1, harmonic_count + 1):
            table += (1.0 / harmonic) * np.sin(u * harmonic)
        table *= 0.55
    _TABLE_CACHE[key] = table
    return table


def _sample_table(table: np.ndarray, freq: float, t: np.ndarray) -> np.ndarray:
    positions = ((freq * TABLE_SIZE) * t) % TABLE_SIZE
    idx = positions.astype(np.int64)
    frac = positions - idx
    nxt = (idx + 1) % TABLE_SIZE
    return table[idx] * (1.0 - frac) + table[nxt] * frac


# Presets are synthesis-parameter sets only. No recorded samples or imitations of existing instruments.
INSTRUMENTS: dict[str, dict[str, Any]] = {
    "subtractive_saw": {
        "label": "減算ソー",
        "osc": "saw",
        "attack": 0.008,
        "decay": 0.08,
        "sustain": 0.72,
        "release": 0.12,
        "filter_brightness": 0.62,
    },
    "soft_triangle": {
        "label": "三角波リード",
        "osc": "triangle",
        "attack": 0.015,
        "decay": 0.12,
        "sustain": 0.68,
        "release": 0.2,
        "filter_brightness": 0.45,
    },
    "fm_bell": {
        "label": "FMベル",
        "osc": "fm",
        "attack": 0.003,
        "decay": 0.5,
        "sustain": 0.18,
        "release": 0.5,
        "fm_ratio": 3.01,
        "fm_index": 2.2,
    },
    "additive_keys": {
        "label": "加算キーズ",
        "osc": "additive",
        "attack": 0.006,
        "decay": 0.3,
        "sustain": 0.35,
        "release": 0.28,
    },
    "sine_bass": {
        "label": "サインベース",
        "osc": "sine",
        "attack": 0.004,
        "decay": 0.08,
        "sustain": 0.86,
        "release": 0.08,
    },
    "synth_kick": {
        "label": "合成キック",
        "osc": "kick",
        "attack": 0.001,
        "decay": 0.05,
        "sustain": 0.25,
        "release": 0.08,
    },
    "noise_hat": {
        "label": "合成ノイズハット",
        "osc": "noise",
        "attack": 0.001,
        "decay": 0.04,
        "sustain": 0.12,
        "release": 0.06,
    },
}


def midi_to_frequency(pitch: int | float) -> float:
    return 440.0 * (2.0 ** ((float(pitch) - 69.0) / 12.0))


def _oscillator(kind: str, freq: float, t: np.ndarray, preset: dict[str, Any]) -> np.ndarray:
    if kind == "fm":
        phase = 2.0 * np.pi * freq * t
        ratio = float(preset.get("fm_ratio", 2.0))
        index = float(preset.get("fm_index", 1.5))
        return np.sin(phase + index * np.sin(phase * ratio))
    if kind == "kick":
        tau = 0.055
        start_ratio = 3.2
        end_freq = max(30.0, freq * 0.5)
        start_freq = end_freq * start_ratio
        sweep_phase = 2.0 * np.pi * (end_freq * t + (start_freq - end_freq) * tau * (1.0 - np.exp(-t / tau)))
        click = np.sin(2.0 * np.pi * freq * 8.0 * t) * np.exp(-t * 160.0) * 0.25
        return np.sin(sweep_phase) + click
    if kind == "noise":
        out = np.zeros_like(t)
        for ratio, amp, phase_offset in ((5.13, 0.34, 0.1), (7.91, 0.25, 1.7), (11.37, 0.2, 2.9), (17.23, 0.15, 0.6)):
            out += amp * np.sin(2.0 * np.pi * freq * ratio * t + phase_offset)
        return out
    brightness = float(preset.get("filter_brightness", 0.6))
    harmonic_limit = None
    if kind not in ("sine", "square", "triangle", "additive"):
        requested = max(3, int(4 + brightness * 12))
        harmonic_limit = max(1, min(requested, int(19_000 / max(freq, 1.0))))
    return _sample_table(_wavetable(kind, brightness, harmonic_limit), freq, t)


def _envelope(times: np.ndarray, duration: float, attack: float, decay: float, sustain: float, release: float) -> np.ndarray:
    env = np.zeros_like(times, dtype=np.float64)
    attack = max(0.0005, attack)
    decay = max(0.0005, decay)
    release = max(0.0005, release)
    in_attack = times < attack
    in_decay = (times >= attack) & (times < attack + decay)
    in_sustain = (times >= attack + decay) & (times <= duration)
    in_release = times > duration
    env[in_attack] = times[in_attack] / attack
    env[in_decay] = 1.0 - (1.0 - sustain) * ((times[in_decay] - attack) / decay)
    env[in_sustain] = sustain
    release_pos = (times[in_release] - duration) / release
    env[in_release] = sustain * np.maximum(0.0, 1.0 - release_pos)
    return env


def render_project_segment(project: Project, start_frame: int, frame_count: int, sample_rate: int = 44_100) -> np.ndarray:
    """Render a project segment as float32 stereo frames. Rendering is deterministic and offline-capable."""
    mix = np.zeros((frame_count, 2), dtype=np.float64)
    if frame_count <= 0:
        return mix.astype(np.float32)
    seconds_per_beat = 60.0 / float(project.tempo)
    segment_start = int(start_frame)
    segment_end = segment_start + frame_count
    segment_times = np.arange(segment_start, segment_end, dtype=np.float64) / sample_rate

    for track in project.tracks:
        preset = INSTRUMENTS.get(track.instrument, INSTRUMENTS["subtractive_saw"])
        for note in track.notes:
            note_start_sec = note.start * seconds_per_beat
            note_duration_sec = note.duration * seconds_per_beat
            note_end_sec = note_start_sec + note_duration_sec + float(preset.get("release", 0.15))
            first_frame = int(np.floor(note_start_sec * sample_rate))
            last_frame = int(np.ceil(note_end_sec * sample_rate))
            lo = max(segment_start, first_frame)
            hi = min(segment_end, last_frame)
            if hi <= lo:
                continue
            offset = lo - segment_start
            length = hi - lo
            absolute_times = segment_times[offset:offset + length]
            note_times = absolute_times - note_start_sec
            freq = midi_to_frequency(note.pitch)
            signal = _oscillator(str(preset.get("osc", "saw")), freq, note_times, preset)
            env = _envelope(
                note_times,
                note_duration_sec,
                float(preset.get("attack", 0.01)),
                float(preset.get("decay", 0.1)),
                float(preset.get("sustain", 0.7)),
                float(preset.get("release", 0.15)),
            )
            velocity = (note.velocity / 127.0) ** 1.35
            mono = signal * env * velocity * float(track.gain) * 0.24
            pan = float(np.clip(track.pan, -1.0, 1.0))
            left_gain = np.cos((pan + 1.0) * np.pi / 4.0)
            right_gain = np.sin((pan + 1.0) * np.pi / 4.0)
            mix[offset:offset + length, 0] += mono * left_gain
            mix[offset:offset + length, 1] += mono * right_gain

    # Soft saturation is part of the synth mixer, keeping exports inside a usable range without hidden limiting.
    mix = np.tanh(mix * 1.15) * 0.82
    return mix.astype(np.float32)


def render_project(project: Project, sample_rate: int = 44_100, tail_seconds: float = 0.6) -> np.ndarray:
    seconds = project.duration_beats() * 60.0 / float(project.tempo) + tail_seconds
    if seconds > MAX_RENDER_SECONDS:
        raise ValueError(f"第1段の再生・書出上限 {MAX_RENDER_SECONDS:g} 秒を超えています")
    frames = max(1, int(np.ceil(seconds * sample_rate)))
    return render_project_segment(project, 0, frames, sample_rate)


def write_wav(project: Project, path: str | Path, sample_rate: int = 44_100) -> dict[str, float | int]:
    frames = render_project(project, sample_rate=sample_rate)
    pcm = np.clip(frames, -1.0, 1.0)
    pcm16 = (pcm * 32767.0).astype("<i2")
    path = Path(path)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm16.tobytes())
    return {"sample_rate": sample_rate, "channels": 2, "frames": int(len(frames)), "seconds": len(frames) / sample_rate}
