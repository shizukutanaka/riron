from __future__ import annotations

import argparse
import json
import sys
import time
import wave
from pathlib import Path

import numpy as np

from .audio import NullPlayer, measure_output_latency, measure_synthesis_performance
from .midi_io import read_midi, write_midi
from .model import ChordEvent, Note, Project
from .synth import write_wav
from .theory import load_default_pack, roman_chord_midi_notes, suggest_next_chords


def choose_progression(pack, tonic: str, mode: str, length: int = 4) -> tuple[list[str], list[dict[str, str]]]:
    """Choose a deterministic functional progression by selecting the first matching explicit-rule suggestion."""
    preferences = {
        "major": ["I", "IV", "V", "I"],
        "minor": ["i", "iv", "v", "i"],
    }
    wanted = preferences.get(mode, preferences["major"])[:length]
    chosen: list[str] = []
    audit: list[dict[str, str]] = []
    current = "START"
    for index in range(length):
        suggestions = suggest_next_chords(pack, tonic, mode, current, limit=8)
        target = wanted[index]
        suggestion = next((s for s in suggestions if s.roman == target), None)
        if suggestion is None:
            if not suggestions:
                raise RuntimeError(f"理論エンジンが {current} からの候補を返しませんでした")
            suggestion = suggestions[0]
        chosen.append(suggestion.roman)
        audit.append({"bar": str(index), "roman": suggestion.roman, "rule_id": suggestion.rule_id, "reason": suggestion.reason})
        current = suggestion.roman
    return chosen, audit


def build_demo_project() -> tuple[Project, list[dict[str, str]]]:
    pack = load_default_pack()
    project = Project(name="Riron Stage1 Success Scenario", tempo=120.0, time_signature=(4, 4), key_tonic="C", key_mode="major")
    chord_track = project.add_track("コード", "additive_keys")
    melody_track = project.add_track("旋律", "soft_triangle")
    progression, audit = choose_progression(pack, project.key_tonic, project.key_mode, 4)
    beats_per_bar = project.beats_per_bar()
    for bar, roman in enumerate(progression):
        project.chord_progression.append(ChordEvent(bar=bar, roman=roman))
        for pitch in roman_chord_midi_notes(pack, project.key_tonic, project.key_mode, roman, octave=3):
            chord_track.add_note(Note(pitch=pitch, start=bar * beats_per_bar, duration=beats_per_bar, velocity=76))
    melody = [
        (72, 0.0, 1.0), (74, 1.0, 0.5), (76, 1.5, 0.5), (79, 2.0, 2.0),
        (77, 4.0, 1.0), (76, 5.0, 0.5), (74, 5.5, 0.5), (72, 6.0, 2.0),
        (74, 8.0, 1.0), (76, 9.0, 0.5), (77, 9.5, 0.5), (79, 10.0, 2.0),
        (76, 12.0, 1.5), (74, 13.5, 0.5), (72, 14.0, 2.0),
    ]
    for pitch, start, duration in melody:
        melody_track.add_note(Note(pitch=pitch, start=start, duration=duration, velocity=96))
    return project, audit


def run_scenario(outdir: Path) -> dict:
    started = time.perf_counter()
    outdir.mkdir(parents=True, exist_ok=True)
    project, audit = build_demo_project()
    project_path = outdir / "success-scenario.riron.json"
    midi_path = outdir / "success-scenario.mid"
    wav_path = outdir / "success-scenario.wav"
    project.save(project_path)

    player = NullPlayer(project, sample_rate=44_100, block_size=256)
    player.start()
    peak = 0.0
    blocks = 0
    while player.playing and blocks < 4000:
        block = player.step()
        blocks += 1
        if block.size:
            peak = max(peak, float(np.max(np.abs(block))))
    if peak <= 0.01:
        raise RuntimeError(f"再生シナリオの音声ピークが小さすぎます: {peak}")

    wav_info = write_wav(project, wav_path, sample_rate=44_100)
    with wave.open(str(wav_path), "rb") as wav:
        wav_read = {"channels": wav.getnchannels(), "sample_width": wav.getsampwidth(), "sample_rate": wav.getframerate(), "frames": wav.getnframes()}
    write_midi(project, midi_path)
    loaded_project, warnings = Project.load(project_path)
    loaded_midi = read_midi(midi_path)
    elapsed = time.perf_counter() - started
    return {
        "ok": True,
        "elapsed_seconds": elapsed,
        "project": str(project_path),
        "midi": str(midi_path),
        "wav": str(wav_path),
        "playback": {"backend": "NullPlayer(fixed-block synthesis)", "blocks": blocks, "peak": peak},
        "wav_info": wav_info,
        "wav_read_back": wav_read,
        "progression": [c.roman for c in project.chord_progression],
        "suggestion_audit": audit,
        "project_roundtrip_notes": sum(len(t.notes) for t in loaded_project.tracks),
        "midi_roundtrip_notes": sum(len(t.notes) for t in loaded_midi.tracks),
        "load_warnings": warnings,
    }


def measure(project_path: str | None = None) -> dict:
    if project_path:
        project, warnings = Project.load(project_path)
    else:
        project, _audit = build_demo_project()
        warnings = []
    offline = measure_synthesis_performance(project)
    device = measure_output_latency(project, measurement=offline)
    return {
        "sample_rate": device.sample_rate,
        "block_size": device.block_size,
        "prerender_ms": offline.prerender_ms,
        "callback_mean_ms": offline.callback_mean_ms,
        "callback_max_ms": offline.callback_max_ms,
        "block_duration_ms": device.block_size / device.sample_rate * 1000.0,
        "reported_output_latency_ms": device.reported_output_latency_ms,
        "estimated_output_latency_ms": device.estimated_output_latency_ms,
        "backend": device.backend,
        "device_error": device.device_error,
        "load_warnings": warnings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Riron stage-1 automation CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    scenario = sub.add_parser("scenario", help="reproduce the first success scenario and export artifacts")
    scenario.add_argument("--outdir", default="out/scenario", type=Path)
    meas = sub.add_parser("measure", help="measure synthesis/output latency")
    meas.add_argument("project", nargs="?")
    export = sub.add_parser("export", help="export a project to WAV and MIDI")
    export.add_argument("project")
    export.add_argument("--outdir", default="out/export", type=Path)
    args = parser.parse_args(argv)

    try:
        if args.command == "scenario":
            result = run_scenario(args.outdir)
        elif args.command == "measure":
            result = measure(args.project)
        else:
            project, warnings = Project.load(args.project)
            args.outdir.mkdir(parents=True, exist_ok=True)
            stem = Path(args.project).stem
            wav_info = write_wav(project, args.outdir / f"{stem}.wav")
            write_midi(project, args.outdir / f"{stem}.mid")
            result = {"ok": True, "wav": wav_info, "warnings": warnings}
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
