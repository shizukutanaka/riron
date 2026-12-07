from __future__ import annotations

import struct
from pathlib import Path

from .model import Note, Project, Track

TPQ = 480
MAX_MIDI_BYTES = 32 * 1024 * 1024
MAX_EVENTS = 500_000

MAJOR_KEY_SIG = {"CB": -7, "GB": -6, "DB": -5, "AB": -4, "EB": -3, "BB": -2, "F": -1, "C": 0, "G": 1, "D": 2, "A": 3, "E": 4, "B": 5, "F#": 6, "C#": 7}
MINOR_KEY_SIG = {"AB": -7, "EB": -6, "BB": -5, "F": -4, "C": -3, "G": -2, "D": -1, "A": 0, "E": 1, "B": 2, "F#": 3, "C#": 4, "G#": 5, "D#": 6, "A#": 7}
MAJOR_BY_SIG = {v: k for k, v in MAJOR_KEY_SIG.items()}
MINOR_BY_SIG = {v: k for k, v in MINOR_KEY_SIG.items()}


class MIDIError(ValueError):
    pass


def _vlq(value: int) -> bytes:
    if value < 0:
        raise MIDIError("negative delta time")
    parts = [value & 0x7F]
    value >>= 7
    while value:
        parts.append(0x80 | (value & 0x7F))
        value >>= 7
    return bytes(reversed(parts))


def _read_vlq(data: bytes, pos: int) -> tuple[int, int]:
    value = 0
    for _ in range(4):
        if pos >= len(data):
            raise MIDIError("可変長数値の途中でデータが終わりました")
        byte = data[pos]
        pos += 1
        value = (value << 7) | (byte & 0x7F)
        if not byte & 0x80:
            return value, pos
    raise MIDIError("可変長数値が長すぎます")


def _meta(delta: int, kind: int, payload: bytes) -> bytes:
    return _vlq(delta) + bytes([0xFF, kind]) + _vlq(len(payload)) + payload


def _event(delta: int, status: int, payload: bytes) -> bytes:
    return _vlq(delta) + bytes([status]) + payload


def _track_chunk(events: list[tuple[int, int, bytes]]) -> bytes:
    events.sort(key=lambda item: (item[0], item[1]))
    body = bytearray()
    last_tick = 0
    for tick, _order, encoded in events:
        # encoded already carries a zero delta; replace it with the delta from the preceding event.
        first_len = len(_vlq(0))
        body += _vlq(tick - last_tick) + encoded[first_len:]
        last_tick = tick
    body += _meta(0, 0x2F, b"")
    return b"MTrk" + struct.pack(">I", len(body)) + bytes(body)


def _key_signature(project: Project) -> tuple[int, int]:
    tonic = project.key_tonic.upper().replace("♯", "#").replace("♭", "B")
    table = MINOR_KEY_SIG if project.key_mode == "minor" else MAJOR_KEY_SIG
    sf = table.get(tonic, 0)
    mi = 1 if project.key_mode == "minor" else 0
    return sf, mi


def write_midi(project: Project, path: str | Path) -> None:
    path = Path(path)
    tempo_us = int(round(60_000_000 / project.tempo))
    numerator, denominator = project.time_signature
    denom_power = {1: 0, 2: 1, 4: 2, 8: 3, 16: 4}.get(denominator, 2)
    sf, mi = _key_signature(project)
    conductor = [
        (0, 0, _meta(0, 0x51, tempo_us.to_bytes(3, "big"))),
        (0, 1, _meta(0, 0x58, bytes([numerator, denom_power, 24, 8]))),
        (0, 2, _meta(0, 0x59, struct.pack("bb", sf, mi))),
    ]
    chunks = [_track_chunk(conductor)]
    for index, track in enumerate(project.tracks):
        channel = index % 16
        events: list[tuple[int, int, bytes]] = [(0, 0, _meta(0, 0x03, track.name.encode("utf-8")[:120]))]
        for note in track.notes:
            start = int(round(note.start * TPQ))
            end = int(round(note.end * TPQ))
            if end <= start:
                end = start + 1
            pitch = int(note.pitch)
            velocity = int(note.velocity)
            events.append((start, 1, _event(0, 0x90 | channel, bytes([pitch, velocity]))))
            events.append((end, 0, _event(0, 0x80 | channel, bytes([pitch, 64]))))
        chunks.append(_track_chunk(events))
    header = b"MThd" + struct.pack(">IHHH", 6, 1, len(chunks), TPQ)
    path.write_bytes(header + b"".join(chunks))


class _Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def take(self, count: int) -> bytes:
        if self.pos + count > len(self.data):
            raise MIDIError("データの途中で終わりました")
        out = self.data[self.pos:self.pos + count]
        self.pos += count
        return out

    def u16(self) -> int:
        return struct.unpack(">H", self.take(2))[0]

    def u32(self) -> int:
        return struct.unpack(">I", self.take(4))[0]


def _parse_track(chunk: bytes, division: int, channelless_index: int) -> tuple[Track, dict[str, object]]:
    pos = 0
    tick = 0
    running_status: int | None = None
    active: dict[tuple[int, int], list[tuple[int, int]]] = {}
    notes: list[Note] = []
    meta: dict[str, object] = {}
    events = 0
    track_name = f"Track {channelless_index}"

    while pos < len(chunk):
        events += 1
        if events > MAX_EVENTS:
            raise MIDIError("イベント数が上限を超えています")
        delta, pos = _read_vlq(chunk, pos)
        tick += delta
        if pos >= len(chunk):
            raise MIDIError("イベント status がありません")
        first = chunk[pos]
        pos += 1
        if first == 0xFF:
            running_status = None
            if pos >= len(chunk):
                raise MIDIError("meta event kind がありません")
            kind = chunk[pos]
            pos += 1
            length, pos = _read_vlq(chunk, pos)
            if pos + length > len(chunk):
                raise MIDIError("meta event の長さが不正です")
            payload = chunk[pos:pos + length]
            pos += length
            if kind == 0x2F:
                break
            if kind == 0x51 and length == 3:
                meta["tempo_us"] = int.from_bytes(payload, "big")
            elif kind == 0x58 and length >= 2:
                meta["time_signature"] = (payload[0], 2 ** payload[1])
            elif kind == 0x59 and length >= 2:
                sf = struct.unpack("b", payload[:1])[0]
                mi = struct.unpack("b", payload[1:2])[0]
                meta["key_signature"] = (sf, mi)
            elif kind == 0x03:
                try:
                    track_name = payload.decode("utf-8", errors="replace") or track_name
                except Exception:
                    pass
            continue
        if first in (0xF0, 0xF7):
            length, pos = _read_vlq(chunk, pos)
            pos += length
            if pos > len(chunk):
                raise MIDIError("SysEx の長さが不正です")
            continue
        if first & 0x80:
            status = first
            running_status = status
        else:
            if running_status is None:
                raise MIDIError("running status の起点がありません")
            status = running_status
            pos -= 1  # first was a data byte
        event_type = status & 0xF0
        channel = status & 0x0F
        needed = 1 if event_type in (0xC0, 0xD0) else 2
        if pos + needed > len(chunk):
            raise MIDIError("channel event のデータが不足しています")
        values = chunk[pos:pos + needed]
        pos += needed
        if event_type in (0x80, 0x90):
            pitch, velocity = values[0], values[1]
            key = (channel, pitch)
            if event_type == 0x90 and velocity > 0:
                active.setdefault(key, []).append((tick, velocity))
            else:
                starts = active.get(key)
                if starts:
                    start_tick, start_velocity = starts.pop(0)
                    if tick > start_tick:
                        notes.append(Note(pitch=pitch, start=start_tick / division, duration=(tick - start_tick) / division, velocity=start_velocity))
        elif event_type in (0xA0, 0xB0, 0xC0, 0xD0, 0xE0):
            continue
        else:
            raise MIDIError(f"未対応の status 0x{status:02x} です")

    notes.sort(key=lambda n: (n.start, n.pitch))
    return Track(name=track_name, notes=notes), meta


def read_midi(path: str | Path, warnings: list[str] | None = None) -> Project:
    path = Path(path)
    if path.stat().st_size > MAX_MIDI_BYTES:
        raise MIDIError(f"MIDI ファイルが上限 {MAX_MIDI_BYTES} bytes を超えています")
    data = path.read_bytes()
    reader = _Reader(data)
    if reader.take(4) != b"MThd":
        raise MIDIError("MThd ヘッダがありません")
    header_len = reader.u32()
    if header_len < 6:
        raise MIDIError("MThd ヘッダが短すぎます")
    fmt = reader.u16()
    ntrks = reader.u16()
    division = reader.u16()
    reader.take(header_len - 6)
    if fmt not in (0, 1):
        raise MIDIError(f"SMF type {fmt} は第1段では読み込めません")
    if division & 0x8000:
        raise MIDIError("SMPTE タイムベースは第1段では読み込めません")
    if division == 0:
        raise MIDIError("PPQ division が0です")
    if ntrks < 1 or ntrks > 512:
        raise MIDIError("トラック数が不正です")

    project = Project(name=path.stem)
    project.tracks = []
    metas: list[dict[str, object]] = []
    for index in range(ntrks):
        if reader.take(4) != b"MTrk":
            raise MIDIError(f"トラック {index + 1} の MTrk ヘッダがありません")
        length = reader.u32()
        chunk = reader.take(length)
        track, meta = _parse_track(chunk, division, index + 1)
        metas.append(meta)
        if track.notes:
            project.tracks.append(track)

    for meta in metas:
        if not any(key in meta for key in ("tempo_us", "time_signature", "key_signature")):
            continue
        if "tempo_us" in meta:
            tempo_us = int(meta["tempo_us"])
            if tempo_us > 0:
                project.tempo = 60_000_000 / tempo_us
        if "time_signature" in meta:
            project.time_signature = meta["time_signature"]  # type: ignore[assignment]
        if "key_signature" in meta:
            sf, mi = meta["key_signature"]  # type: ignore[misc]
            table = MINOR_BY_SIG if mi else MAJOR_BY_SIG
            project.key_tonic = table.get(sf, "C")
            project.key_mode = "minor" if mi else "major"
        break
    repair_warnings: list[str] = []
    repaired = Project.from_dict(project.to_dict(), repair_warnings)
    if warnings is not None:
        warnings.extend(repair_warnings)
    return repaired
