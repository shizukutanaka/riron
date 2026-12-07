from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Iterable

MAX_THEORY_PACK_BYTES = 8 * 1024 * 1024
MAX_ENTRIES = 5000
MAX_RULES = 1000


class TheoryPackError(ValueError):
    pass


def _reject_json_constant(value: str) -> None:
    raise TheoryPackError(f"JSONで許可されない定数です: {value}")


@dataclass(frozen=True)
class TheoryEntry:
    id: str
    category: str
    title: str
    domain: str
    summary: str
    facts: tuple[str, ...]
    pack_id: str
    pack_name: str
    official: bool

    def display_source(self) -> str:
        origin = "公式理論パック" if self.official else "外部理論パック（利用者の選択）"
        return f"{origin} / {self.domain}"


@dataclass(frozen=True)
class Suggestion:
    roman: str
    function: str
    reason: str
    rule_id: str
    source: str


@dataclass
class TheoryPack:
    pack_id: str
    name: str
    version: int
    official: bool
    scope_note: str
    entries: list[TheoryEntry]
    scales: dict[str, dict[str, Any]]
    harmony: dict[str, dict[str, Any]]
    note_pitch_classes: dict[str, int]
    chord_quality_offsets: dict[str, list[int]]
    transition_rules: list[dict[str, Any]]
    path: Path | None = None

    @classmethod
    def from_file(cls, path: str | Path) -> "TheoryPack":
        path = Path(path)
        if path.stat().st_size > MAX_THEORY_PACK_BYTES:
            raise TheoryPackError(f"理論パックが上限 {MAX_THEORY_PACK_BYTES} bytes を超えています")
        try:
            raw = json.loads(path.read_text(encoding="utf-8"), parse_constant=_reject_json_constant)
        except json.JSONDecodeError as exc:
            raise TheoryPackError(f"理論パックがJSONとして読めません: {exc}") from exc
        if not isinstance(raw, dict):
            raise TheoryPackError("理論パックの最上位はオブジェクトである必要があります")
        pack_id = str(raw.get("pack_id", ""))
        name = str(raw.get("name", pack_id or path.stem))
        try:
            version = int(raw.get("version", 0))
        except (TypeError, ValueError) as exc:
            raise TheoryPackError("version は整数である必要があります") from exc
        official = bool(raw.get("official", False))
        if not pack_id:
            raise TheoryPackError("pack_id がありません")
        if version < 1:
            raise TheoryPackError("version は1以上である必要があります")
        entries: list[TheoryEntry] = []
        seen: set[str] = set()
        raw_entries = raw.get("entries", [])
        if not isinstance(raw_entries, list):
            raise TheoryPackError("entries は配列である必要があります")
        if len(raw_entries) > MAX_ENTRIES:
            raise TheoryPackError(f"理論項目数が上限 {MAX_ENTRIES} を超えています")
        for item in raw_entries:
            if not isinstance(item, dict) or not isinstance(item.get("facts", []), list):
                raise TheoryPackError(f"理論項目の形が不正です: {item!r}")
            try:
                entry = TheoryEntry(
                    id=str(item["id"]),
                    category=str(item["category"]),
                    title=str(item["title"]),
                    domain=str(item["domain"]),
                    summary=str(item["summary"]),
                    facts=tuple(str(x) for x in item.get("facts", [])),
                    pack_id=pack_id,
                    pack_name=name,
                    official=official,
                )
            except (KeyError, TypeError) as exc:
                raise TheoryPackError(f"理論項目に必須項目がありません: {item!r}") from exc
            if entry.id in seen:
                raise TheoryPackError(f"理論項目 id が重複しています: {entry.id}")
            seen.add(entry.id)
            entries.append(entry)
        if not entries:
            raise TheoryPackError("理論項目 entries が空です")
        scales = raw.get("scales", {})
        harmony = raw.get("harmony", {})
        rules = raw.get("transition_rules", [])
        note_pitch_classes = raw.get("note_pitch_classes", {})
        chord_quality_offsets = raw.get("chord_quality_offsets", {})
        if isinstance(rules, list) and len(rules) > MAX_RULES:
            raise TheoryPackError(f"進行規則数が上限 {MAX_RULES} を超えています")
        if not isinstance(scales, dict) or not isinstance(harmony, dict) or not isinstance(rules, list) or not isinstance(note_pitch_classes, dict) or not isinstance(chord_quality_offsets, dict):
            raise TheoryPackError("scales/harmony/transition_rules/note_pitch_classes/chord_quality_offsets の型が不正です")
        _validate_theory_data(scales, harmony, rules, note_pitch_classes, chord_quality_offsets)
        return cls(
            pack_id=pack_id,
            name=name,
            version=version,
            official=official,
            scope_note=str(raw.get("scope_note", "")),
            entries=entries,
            scales=scales,
            harmony=harmony,
            note_pitch_classes={str(k): int(v) for k, v in note_pitch_classes.items()},
            chord_quality_offsets={str(k): [int(x) for x in v] for k, v in chord_quality_offsets.items()},
            transition_rules=rules,
            path=path,
        )


def _validate_theory_data(scales: dict[str, dict[str, Any]], harmony: dict[str, dict[str, Any]], rules: list[dict[str, Any]], note_pitch_classes: dict[str, Any], chord_quality_offsets: dict[str, Any]) -> None:
    if not note_pitch_classes or any(not isinstance(v, int) or v < 0 or v > 11 for v in note_pitch_classes.values()):
        raise TheoryPackError("note_pitch_classes は0–11の整数を持つ必要があります")
    if not chord_quality_offsets:
        raise TheoryPackError("chord_quality_offsets がありません")
    for quality, offsets in chord_quality_offsets.items():
        if not isinstance(offsets, list) or not offsets or any(not isinstance(x, int) or x < 0 or x > 24 for x in offsets):
            raise TheoryPackError(f"和音 quality {quality} の offsets が不正です")
    for mode, scale in scales.items():
        intervals = scale.get("intervals", []) if isinstance(scale, dict) else []
        if not isinstance(intervals, list) or not intervals:
            raise TheoryPackError(f"音階 {mode} の intervals が不正です")
        if any(not isinstance(x, int) or x < 0 or x > 11 for x in intervals):
            raise TheoryPackError(f"音階 {mode} の intervals は0–11の整数配列である必要があります")
    for mode, table in harmony.items():
        degrees = table.get("degrees", {}) if isinstance(table, dict) else {}
        if mode not in scales or not isinstance(degrees, dict) or not degrees:
            raise TheoryPackError(f"和声表 {mode} が不正です")
        scale_len = len(scales[mode]["intervals"])
        for roman, degree in degrees.items():
            if not isinstance(degree, dict):
                raise TheoryPackError(f"度数 {roman} が不正です")
            root_degree = degree.get("root_degree")
            quality = degree.get("quality")
            if not isinstance(root_degree, int) or not 0 <= root_degree < scale_len:
                raise TheoryPackError(f"度数 {roman} の root_degree が音階の範囲外です")
            if quality not in chord_quality_offsets:
                raise TheoryPackError(f"度数 {roman} の quality が未対応です: {quality}")
    for rule in rules:
        if not isinstance(rule, dict) or not isinstance(rule.get("id"), str):
            raise TheoryPackError("進行規則に id がありません")
        if not isinstance(rule.get("from", []), list) or not isinstance(rule.get("to", []), list):
            raise TheoryPackError(f"進行規則 {rule.get('id')} の from/to は配列である必要があります")


def default_pack_path() -> Path:
    return Path(__file__).resolve().parent / "data" / "theory" / "core.json"


def load_default_pack() -> TheoryPack:
    return load_packs([default_pack_path()], trusted_official=True)[0]


def _mark_official(pack: TheoryPack, official: bool) -> TheoryPack:
    pack.official = official
    pack.entries = [replace(entry, official=official) for entry in pack.entries]
    return pack


def load_packs(paths: Iterable[str | Path], trusted_official: bool = False) -> list[TheoryPack]:
    packs = [_mark_official(TheoryPack.from_file(path), trusted_official) for path in paths]
    ids: set[str] = set()
    for pack in packs:
        if pack.pack_id in ids:
            raise TheoryPackError(f"理論パック id が重複しています: {pack.pack_id}")
        ids.add(pack.pack_id)
    return packs


def normalize_note_name(name: str) -> str:
    text = name.strip().replace("♯", "#").replace("♭", "B")
    if not text:
        raise ValueError("音名が空です")
    key = text[0].upper() + text[1:].upper()
    return key


def tonic_pitch_class(pack: TheoryPack, tonic: str) -> int:
    key = normalize_note_name(tonic)
    if key not in pack.note_pitch_classes:
        raise ValueError(f"音名を解釈できません: {tonic}")
    return pack.note_pitch_classes[key]


def scale_pitch_classes(pack: TheoryPack, tonic: str, mode: str) -> list[int]:
    scale = pack.scales.get(mode)
    if scale is None:
        raise ValueError(f"この理論パックは mode={mode} を持ちません")
    root = tonic_pitch_class(pack, tonic)
    return [(root + int(interval)) % 12 for interval in scale["intervals"]]


def degree_map(pack: TheoryPack, mode: str) -> dict[str, dict[str, Any]]:
    table = pack.harmony.get(mode, {}).get("degrees", {})
    if not table:
        raise ValueError(f"この理論パックは mode={mode} の度数表を持ちません")
    return table


def roman_chord_pitch_classes(pack: TheoryPack, tonic: str, mode: str, roman: str) -> list[int]:
    degrees = degree_map(pack, mode)
    if roman not in degrees:
        raise ValueError(f"この調では度数 {roman} を解釈できません")
    degree = degrees[roman]
    scale_pcs = scale_pitch_classes(pack, tonic, mode)
    root = scale_pcs[int(degree["root_degree"])]
    quality = str(degree["quality"])
    return sorted({(root + offset) % 12 for offset in pack.chord_quality_offsets[quality]})


def roman_chord_midi_notes(pack: TheoryPack, tonic: str, mode: str, roman: str, octave: int = 4) -> list[int]:
    """Return a close-position triad around the requested octave."""
    base = 12 * (octave + 1)
    degrees = degree_map(pack, mode)
    degree = degrees[roman]
    scale_pcs = scale_pitch_classes(pack, tonic, mode)
    root_pc = scale_pcs[int(degree["root_degree"])]
    quality = str(degree["quality"])
    root_note = base + root_pc
    while root_note < base + 3:
        root_note += 12
    while root_note >= base + 12:
        root_note -= 12
    notes = [root_note + offset for offset in pack.chord_quality_offsets[quality]]
    return [max(0, min(127, n)) for n in notes]


def function_of_roman(pack: TheoryPack, mode: str, roman: str) -> str:
    return str(degree_map(pack, mode)[roman]["function"])


def _target_pitch_class(pack: TheoryPack, tonic: str, mode: str, roman: str) -> int:
    degrees = degree_map(pack, mode)
    degree = degrees[roman]
    return scale_pitch_classes(pack, tonic, mode)[int(degree["root_degree"])]


def _rule_applies(rule: dict[str, Any], mode: str, current: str) -> bool:
    return rule.get("mode") in (mode, "both") and current in rule.get("from", [])


def suggest_next_chords(pack: TheoryPack, tonic: str, mode: str, current_roman: str = "START", limit: int = 8) -> list[Suggestion]:
    """Suggest diatonic next chords. Every suggestion carries a rule id and a human-readable reason."""
    current = current_roman or "START"
    degrees = degree_map(pack, mode)
    if current != "START" and current not in degrees:
        raise ValueError(f"現在の和音 {current} はこの調では解釈できません")
    out: list[Suggestion] = []
    seen: set[str] = set()
    source = "公式理論パック" if pack.official else "外部理論パック（利用者の選択）"

    def add(rule: dict[str, Any], roman: str, reason: str) -> None:
        if roman in degrees and roman not in seen:
            info = degrees[roman]
            seen.add(roman)
            out.append(Suggestion(
                roman=roman,
                function=str(info["function"]),
                reason=reason,
                rule_id=str(rule["id"]),
                source=source,
            ))

    for rule in pack.transition_rules:
        if not _rule_applies(rule, mode, current):
            continue
        targets = [str(x) for x in rule.get("to", [])]
        template = str(rule.get("reason_template", "{to} を選べます。"))
        if rule.get("id") == "rule.circle-descending-fifth" and current in degrees:
            current_pc = _target_pitch_class(pack, tonic, mode, current)
            targets = [
                roman for roman in targets
                if roman in degrees and (_target_pitch_class(pack, tonic, mode, roman) - current_pc) % 12 == 5
            ]
        for roman in targets:
            if roman not in degrees:
                continue
            info = degrees[roman]
            reason = (template
                      .replace("{to}", roman)
                      .replace("{function}", str(info["function"]))
                      .replace("{label}", str(info["label"])))
            add(rule, roman, reason)
        if len(out) >= limit:
            break
    return out[:limit]


def search_theory(packs: Iterable[TheoryPack], query: str = "") -> list[TheoryEntry]:
    needle = query.strip().lower()
    entries = [entry for pack in packs for entry in pack.entries]
    if not needle:
        return sorted(entries, key=lambda e: (e.category, e.title))
    def blob(entry: TheoryEntry) -> str:
        return " ".join([entry.id, entry.category, entry.title, entry.domain, entry.summary, *entry.facts]).lower()
    return sorted((entry for entry in entries if needle in blob(entry)), key=lambda e: (e.category, e.title))


def categories(packs: Iterable[TheoryPack]) -> list[str]:
    return sorted({entry.category for pack in packs for entry in pack.entries})
