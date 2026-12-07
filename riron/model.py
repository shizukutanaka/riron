from __future__ import annotations

import json
import math
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

FILE_FORMAT = "riron-project"
FILE_VERSION = 1
MAX_PROJECT_BYTES = 32 * 1024 * 1024
MAX_NOTES = 200_000


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"JSONで許可されない定数です: {value}")


def _as_float(value: Any, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


def _as_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


@dataclass
class Note:
    pitch: int
    start: float
    duration: float
    velocity: int = 96
    id: str = field(default_factory=lambda: uuid.uuid4().hex)

    @property
    def end(self) -> float:
        return self.start + self.duration

    def normalized(self) -> "Note":
        return Note(
            pitch=int(_clamp(_as_int(self.pitch, 60), 0, 127)),
            start=max(0.0, _as_float(self.start, 0.0)),
            duration=max(0.01, _as_float(self.duration, 1.0)),
            velocity=int(_clamp(_as_int(self.velocity, 96), 1, 127)),
            id=str(self.id or uuid.uuid4().hex),
        )

    def to_dict(self) -> dict[str, Any]:
        n = self.normalized()
        return {"id": n.id, "pitch": n.pitch, "start": n.start, "duration": n.duration, "velocity": n.velocity}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Note":
        return cls(
            id=str(data.get("id", uuid.uuid4().hex)),
            pitch=int(data.get("pitch", 60)),
            start=float(data.get("start", 0.0)),
            duration=float(data.get("duration", 1.0)),
            velocity=int(data.get("velocity", 96)),
        ).normalized()


@dataclass
class Track:
    name: str
    instrument: str = "subtractive_saw"
    notes: list[Note] = field(default_factory=list)
    gain: float = 0.8
    pan: float = 0.0
    id: str = field(default_factory=lambda: uuid.uuid4().hex)

    def add_note(self, note: Note) -> Note:
        note = note.normalized()
        self.notes.append(note)
        self.notes.sort(key=lambda n: (n.start, n.pitch, n.id))
        return note

    def delete_note(self, note_id: str) -> bool:
        before = len(self.notes)
        self.notes = [n for n in self.notes if n.id != note_id]
        return len(self.notes) != before

    def find_note(self, note_id: str) -> Note | None:
        return next((n for n in self.notes if n.id == note_id), None)

    def duplicate_note(self, note_id: str) -> Note | None:
        source = self.find_note(note_id)
        if source is None:
            return None
        copy = Note(source.pitch, source.start + source.duration, source.duration, source.velocity)
        return self.add_note(copy)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "instrument": self.instrument,
            "gain": float(_clamp(_as_float(self.gain, 0.8), 0.0, 2.0)),
            "pan": float(_clamp(_as_float(self.pan, 0.0), -1.0, 1.0)),
            "notes": [n.to_dict() for n in sorted(self.notes, key=lambda n: (n.start, n.pitch, n.id))],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], warnings: list[str]) -> "Track":
        raw_notes = data.get("notes", [])
        notes: list[Note] = []
        if not isinstance(raw_notes, list):
            warnings.append(f"トラック {data.get('name', '?')} の notes が配列ではないため空に直しました")
        else:
            for item in raw_notes[:MAX_NOTES]:
                try:
                    before = dict(item)
                    note = Note.from_dict(before)
                    after = note.to_dict()
                    for key in ("pitch", "start", "duration", "velocity"):
                        if before.get(key) != after[key]:
                            warnings.append(f"ノート {before.get('id', '?')} の {key} を範囲内に直しました")
                    notes.append(note)
                except (TypeError, ValueError, AttributeError):
                    warnings.append("読めないノートを1件除外しました")
        if isinstance(raw_notes, list) and len(raw_notes) > MAX_NOTES:
            warnings.append(f"ノート数が上限 {MAX_NOTES} を超えたため末尾を除外しました")
        return cls(
            id=str(data.get("id", uuid.uuid4().hex)),
            name=str(data.get("name", "Track")),
            instrument=str(data.get("instrument", "subtractive_saw")),
            notes=notes,
            gain=_as_float(data.get("gain", 0.8), 0.8),
            pan=_as_float(data.get("pan", 0.0), 0.0),
        )


@dataclass
class ChordEvent:
    bar: int
    roman: str

    def to_dict(self) -> dict[str, Any]:
        return {"bar": int(self.bar), "roman": self.roman}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ChordEvent":
        return cls(bar=min(1_000_000, max(0, _as_int(data.get("bar", 0), 0))), roman=str(data.get("roman", "I")))


@dataclass
class Project:
    name: str = "Untitled"
    tempo: float = 120.0
    time_signature: tuple[int, int] = (4, 4)
    key_tonic: str = "C"
    key_mode: str = "major"
    tracks: list[Track] = field(default_factory=list)
    chord_progression: list[ChordEvent] = field(default_factory=list)

    def beats_per_bar(self) -> float:
        return float(self.time_signature[0] * 4 / self.time_signature[1])

    def duration_beats(self) -> float:
        end = 0.0
        for track in self.tracks:
            for note in track.notes:
                end = max(end, note.end)
        for chord in self.chord_progression:
            end = max(end, (chord.bar + 1) * self.beats_per_bar())
        return max(end, self.beats_per_bar() * 4)

    def add_track(self, name: str | None = None, instrument: str = "subtractive_saw") -> Track:
        track = Track(name=name or f"Track {len(self.tracks) + 1}", instrument=instrument)
        self.tracks.append(track)
        return track

    def to_dict(self) -> dict[str, Any]:
        return {
            "file_format": FILE_FORMAT,
            "file_version": FILE_VERSION,
            "name": self.name,
            "tempo": _as_float(self.tempo, 120.0),
            "time_signature": {"numerator": int(self.time_signature[0]), "denominator": int(self.time_signature[1])},
            "key": {"tonic": self.key_tonic, "mode": self.key_mode},
            "tracks": [t.to_dict() for t in self.tracks],
            "chord_progression": [c.to_dict() for c in sorted(self.chord_progression, key=lambda c: c.bar)],
        }

    def save(self, path: str | Path) -> None:
        payload = json.dumps(self.to_dict(), ensure_ascii=False, indent=2, sort_keys=True)
        Path(path).write_text(payload + "\n", encoding="utf-8")

    @classmethod
    def from_dict(cls, data: dict[str, Any], warnings: list[str] | None = None) -> "Project":
        warnings = warnings if warnings is not None else []
        if data.get("file_format") != FILE_FORMAT:
            warnings.append("file_format が不明です。現在の形式として読みました")
        version = _as_int(data.get("file_version", FILE_VERSION), FILE_VERSION)
        if version > FILE_VERSION:
            warnings.append(f"新しい file_version {version} を現在の版 {FILE_VERSION} として読みました")
        ts_data = data.get("time_signature", {})
        if isinstance(ts_data, dict):
            numerator = _as_int(ts_data.get("numerator", 4), 4)
            denominator = _as_int(ts_data.get("denominator", 4), 4)
        elif isinstance(ts_data, (list, tuple)) and len(ts_data) == 2:
            numerator, denominator = _as_int(ts_data[0], 4), _as_int(ts_data[1], 4)
        else:
            numerator, denominator = 4, 4
            warnings.append("拍子を読めないため 4/4 に直しました")
        if numerator < 1 or numerator > 32 or denominator not in (1, 2, 4, 8, 16):
            numerator, denominator = 4, 4
            warnings.append("拍子が範囲外のため 4/4 に直しました")
        key_data = data.get("key", {})
        if not isinstance(key_data, dict):
            key_data = {}
            warnings.append("調の情報を読めないため C major に直しました")
        mode = str(key_data.get("mode", "major"))
        if mode not in ("major", "minor"):
            mode = "major"
            warnings.append("第1段で扱える調は長調・短調のみのため長調に直しました")
        tracks: list[Track] = []
        raw_tracks = data.get("tracks", [])
        if isinstance(raw_tracks, list):
            tracks = [Track.from_dict(t, warnings) for t in raw_tracks if isinstance(t, dict)]
        else:
            warnings.append("tracks が配列ではないため空に直しました")
        progression: list[ChordEvent] = []
        raw_progression = data.get("chord_progression", [])
        if isinstance(raw_progression, list):
            for item in raw_progression:
                try:
                    progression.append(ChordEvent.from_dict(item))
                except (TypeError, ValueError, AttributeError):
                    warnings.append("読めないコード位置を1件除外しました")
        else:
            warnings.append("chord_progression が配列ではないため空に直しました")
        tempo = _as_float(data.get("tempo", 120.0), 120.0)
        if not 20.0 <= tempo <= 400.0:
            tempo = 120.0
            warnings.append("テンポが範囲外のため 120 に直しました")
        return cls(
            name=str(data.get("name", "Untitled")),
            tempo=tempo,
            time_signature=(numerator, denominator),
            key_tonic=str(key_data.get("tonic", "C")),
            key_mode=mode,
            tracks=tracks,
            chord_progression=progression,
        )

    @classmethod
    def load(cls, path: str | Path) -> tuple["Project", list[str]]:
        path = Path(path)
        if path.stat().st_size > MAX_PROJECT_BYTES:
            raise ValueError(f"プロジェクトファイルが上限 {MAX_PROJECT_BYTES} bytes を超えています")
        data = json.loads(path.read_text(encoding="utf-8"), parse_constant=_reject_json_constant)
        if not isinstance(data, dict):
            raise ValueError("プロジェクトの最上位はオブジェクトである必要があります")
        warnings: list[str] = []
        return cls.from_dict(data, warnings), warnings
