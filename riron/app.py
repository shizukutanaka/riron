from __future__ import annotations

import argparse
import copy
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .audio import PlaybackUnavailable, StreamPlayer
from .i18n import Translator, available_languages
from .midi_io import MIDIError, read_midi, write_midi
from .model import ChordEvent, Note, Project, Track
from .synth import INSTRUMENTS, write_wav
from .theory import (
    Suggestion,
    TheoryPack,
    TheoryPackError,
    load_default_pack,
    load_packs,
    roman_chord_midi_notes,
    search_theory,
    suggest_next_chords,
)

PITCH_LOW = 36
PITCH_HIGH = 96
ROW_H = 13
BEAT_W = 34
LEFT_PAD = 54
TOP_PAD = 26
SNAP = 0.25


def _beats_text(value: float) -> str:
    return f"{value:g}"


class UndoStack:
    def __init__(self, limit: int = 100):
        self.undo_items: list[dict] = []
        self.redo_items: list[dict] = []
        self.limit = limit

    def checkpoint(self, project: Project) -> None:
        self.undo_items.append(copy.deepcopy(project.to_dict()))
        if len(self.undo_items) > self.limit:
            self.undo_items.pop(0)
        self.redo_items.clear()

    def undo(self, project: Project) -> dict | None:
        if not self.undo_items:
            return None
        self.redo_items.append(copy.deepcopy(project.to_dict()))
        return self.undo_items.pop()

    def redo(self, project: Project) -> dict | None:
        if not self.redo_items:
            return None
        self.undo_items.append(copy.deepcopy(project.to_dict()))
        return self.redo_items.pop()

    def clear(self) -> None:
        self.undo_items.clear()
        self.redo_items.clear()


class PianoRoll(ttk.Frame):
    def __init__(self, master: tk.Misc, app: "RironApp"):
        super().__init__(master)
        self.app = app
        self.canvas = tk.Canvas(self, bg="#171a20", highlightthickness=0, width=980, height=520)
        self.hbar = ttk.Scrollbar(self, orient="horizontal", command=self.canvas.xview)
        self.vbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=self.hbar.set, yscrollcommand=self.vbar.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.vbar.grid(row=0, column=1, sticky="ns")
        self.hbar.grid(row=1, column=0, sticky="ew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.item_notes: dict[int, str] = {}
        self.selected_note_id: str | None = None
        self.drag_mode: str | None = None
        self.drag_note_id: str | None = None
        self.drag_start_x = 0.0
        self.drag_start_y = 0.0
        self.drag_original: tuple[float, float, int] | None = None
        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)
        self.canvas.bind("<ButtonPress-3>", self.on_right_click)
        self.canvas.bind("<Delete>", self.delete_selected)
        self.canvas.bind("<Control-d>", self.duplicate_selected)
        self.canvas.bind("<Control-D>", self.duplicate_selected)
        self.canvas.focus_set()

    def beat_to_x(self, beat: float) -> float:
        return LEFT_PAD + beat * BEAT_W

    def x_to_beat(self, x: float) -> float:
        return max(0.0, (x - LEFT_PAD) / BEAT_W)

    def pitch_to_y(self, pitch: int) -> float:
        return TOP_PAD + (PITCH_HIGH - pitch) * ROW_H

    def y_to_pitch(self, y: float) -> int:
        return max(PITCH_LOW, min(PITCH_HIGH, int(PITCH_HIGH - (y - TOP_PAD) / ROW_H + 0.5)))

    def snap(self, beat: float) -> float:
        return round(beat / SNAP) * SNAP

    def canvas_xy(self, event) -> tuple[float, float]:
        return self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)

    def selected_track(self) -> Track:
        return self.app.selected_track()

    def redraw(self) -> None:
        project = self.app.project
        self.canvas.delete("all")
        self.item_notes.clear()
        max_beat = max(32.0, project.duration_beats() + 8.0)
        width = LEFT_PAD + max_beat * BEAT_W + 80
        height = TOP_PAD + (PITCH_HIGH - PITCH_LOW + 1) * ROW_H + 30
        self.canvas.configure(scrollregion=(0, 0, width, height))

        black_pcs = {1, 3, 6, 8, 10}
        for pitch in range(PITCH_LOW, PITCH_HIGH + 1):
            y = self.pitch_to_y(pitch)
            fill = "#20242d" if pitch % 12 in black_pcs else "#252a35"
            self.canvas.create_rectangle(LEFT_PAD, y, width, y + ROW_H, fill=fill, outline="#303642")
            octave = pitch // 12 - 1
            if pitch % 12 == 0:
                self.canvas.create_text(8, y + ROW_H / 2, anchor="w", fill="#c8d0e0", text=f"C{octave}", font=("TkDefaultFont", 8))
        beats_per_bar = project.beats_per_bar()
        beat = 0.0
        while beat <= max_beat:
            x = self.beat_to_x(beat)
            bar_line = abs((beat / beats_per_bar) - round(beat / beats_per_bar)) < 0.001
            color = "#768094" if bar_line else "#3a4150"
            width_line = 2 if bar_line else 1
            self.canvas.create_line(x, TOP_PAD, x, height - 20, fill=color, width=width_line)
            if bar_line:
                self.canvas.create_text(x + 3, 8, anchor="nw", fill="#aeb8ca", text=str(int(round(beat / beats_per_bar)) + 1), font=("TkDefaultFont", 8))
            beat += 1.0

        for chord in project.chord_progression:
            x = self.beat_to_x(chord.bar * beats_per_bar)
            self.canvas.create_rectangle(x, 15, x + beats_per_bar * BEAT_W, TOP_PAD, fill="#26364a", outline="#537aa5")
            self.canvas.create_text(x + 4, 16, anchor="nw", fill="#d9ecff", text=chord.roman, font=("TkDefaultFont", 8, "bold"))

        selected = self.selected_track()
        for other in self.app.project.tracks:
            if other is selected:
                continue
            for note in other.notes:
                x1 = self.beat_to_x(note.start)
                x2 = self.beat_to_x(note.end)
                y1 = self.pitch_to_y(note.pitch)
                self.canvas.create_rectangle(x1, y1 + 3, x2, y1 + ROW_H - 3, fill="#3c4d63", outline="#4f647d")

        track = selected
        for note in track.notes:
            x1 = self.beat_to_x(note.start)
            x2 = self.beat_to_x(note.end)
            y1 = self.pitch_to_y(note.pitch)
            y2 = y1 + ROW_H
            selected = note.id == self.selected_note_id
            fill = "#ffbf69" if selected else "#68d391"
            outline = "#fff1c7" if selected else "#a7f3d0"
            item = self.canvas.create_rectangle(x1, y1 + 1, x2, y2 - 1, fill=fill, outline=outline, width=1)
            self.item_notes[item] = note.id
            self.canvas.create_text(x1 + 3, y1 + 1, anchor="nw", fill="#102017", text=str(note.pitch), font=("TkDefaultFont", 7))

        position = getattr(self.app.player, "position_seconds", 0.0) if self.app.player else 0.0
        beat_pos = position * project.tempo / 60.0
        x = self.beat_to_x(beat_pos)
        self.playhead = self.canvas.create_line(x, 0, x, height, fill="#ff5c7a", width=2)

    def hit_test(self, x: float, y: float) -> tuple[Note | None, str | None]:
        track = self.selected_track()
        for note in reversed(track.notes):
            x1, x2 = self.beat_to_x(note.start), self.beat_to_x(note.end)
            y1, y2 = self.pitch_to_y(note.pitch), self.pitch_to_y(note.pitch) + ROW_H
            if x1 <= x <= x2 and y1 <= y <= y2:
                mode = "resize" if x >= x2 - 6 else "move"
                return note, mode
        return None, None

    def on_press(self, event) -> None:
        self.canvas.focus_set()
        x, y = self.canvas_xy(event)
        if y < TOP_PAD:
            return
        note, mode = self.hit_test(x, y)
        if note is not None:
            self.selected_note_id = note.id
            self.drag_mode = mode
            self.drag_note_id = note.id
            self.drag_start_x = x
            self.drag_start_y = y
            self.drag_original = (note.start, note.duration, note.pitch)
            self.app.undo.checkpoint(self.app.project)
            self.redraw()
            return
        beat = self.snap(self.x_to_beat(x))
        pitch = self.y_to_pitch(y)
        track = self.selected_track()
        self.app.undo.checkpoint(self.app.project)
        created = track.add_note(Note(pitch=pitch, start=beat, duration=1.0))
        self.selected_note_id = created.id
        self.app.mark_dirty()
        self.redraw()

    def on_drag(self, event) -> None:
        if not self.drag_note_id or not self.drag_mode or self.drag_original is None:
            return
        track = self.selected_track()
        note = track.find_note(self.drag_note_id)
        if note is None:
            return
        x, y = self.canvas_xy(event)
        dx_beats = self.snap(self.x_to_beat(x) - self.x_to_beat(self.drag_start_x))
        if self.drag_mode == "move":
            start0, duration0, pitch0 = self.drag_original
            note.start = max(0.0, self.snap(start0 + dx_beats))
            note.duration = duration0
            dy_rows = round((y - self.drag_start_y) / ROW_H)
            note.pitch = max(PITCH_LOW, min(PITCH_HIGH, pitch0 - dy_rows))
        elif self.drag_mode == "resize":
            end_beat = max(note.start + SNAP, self.snap(self.x_to_beat(x)))
            note.duration = end_beat - note.start
        track.notes.sort(key=lambda n: (n.start, n.pitch, n.id))
        self.redraw()

    def on_release(self, event) -> None:
        if self.drag_note_id:
            self.app.mark_dirty()
        self.drag_mode = None
        self.drag_note_id = None
        self.drag_original = None
        self.redraw()

    def on_right_click(self, event) -> None:
        x, y = self.canvas_xy(event)
        note, _mode = self.hit_test(x, y)
        if note is not None:
            self.selected_note_id = note.id
            self.delete_selected()

    def delete_selected(self, event=None):
        if not self.selected_note_id:
            return "break"
        self.app.undo.checkpoint(self.app.project)
        if self.selected_track().delete_note(self.selected_note_id):
            self.selected_note_id = None
            self.app.mark_dirty()
            self.redraw()
        return "break"

    def duplicate_selected(self, event=None):
        if not self.selected_note_id:
            return "break"
        self.app.undo.checkpoint(self.app.project)
        copy_note = self.selected_track().duplicate_note(self.selected_note_id)
        if copy_note:
            self.selected_note_id = copy_note.id
            self.app.mark_dirty()
            self.redraw()
        return "break"


class RironApp(tk.Tk):
    def __init__(self, language: str = "ja", project_path: str | None = None):
        super().__init__()
        self.tr = Translator(language)
        self.title(self.tr.t("app_title"))
        self.geometry("1280x780")
        self.minsize(980, 620)
        self.project = self._initial_project()
        self.undo = UndoStack()
        self.project_path: Path | None = None
        self.player: StreamPlayer | None = None
        self.loop_var = tk.BooleanVar(value=False)
        self.status_var = tk.StringVar(value=self.tr.t("status_ready"))
        self.tempo_var = tk.StringVar(value="120")
        self.key_var = tk.StringVar(value="C")
        self.mode_var = tk.StringVar(value="major")
        self.meter_num_var = tk.StringVar(value="4")
        self.meter_den_var = tk.StringVar(value="4")
        self.track_var = tk.StringVar()
        self.instrument_var = tk.StringVar()
        self.pack_var = tk.StringVar()
        self.pack_scope_var = tk.StringVar()
        self.suggestion_index = tk.IntVar(value=0)
        self.suggestions: list[Suggestion] = []
        try:
            self.packs = [load_default_pack()]
        except TheoryPackError as exc:
            self.packs = []
            messagebox.showerror("Riron", str(exc), parent=self)
        self.active_pack: TheoryPack | None = self.packs[0] if self.packs else None
        if project_path:
            self.open_project(Path(project_path), initial=True)
        self._build_ui()
        self.refresh_all()
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    def _initial_project(self) -> Project:
        project = Project(name="Untitled")
        project.add_track("コード", "additive_keys")
        project.add_track("旋律", "soft_triangle")
        return project

    def _build_ui(self) -> None:
        outer = ttk.Frame(self)
        outer.pack(fill="both", expand=True)

        toolbar = ttk.Frame(outer, padding=(6, 4))
        toolbar.pack(fill="x")
        for label_key, cmd in (
            ("new", self.new_project), ("open", self.open_project_dialog), ("save", self.save_project),
            ("save_as", self.save_project_as), ("import_midi", self.import_midi_dialog),
            ("export_midi", self.export_midi_dialog), ("export_wav", self.export_wav_dialog),
        ):
            ttk.Button(toolbar, text=self.tr.t(label_key), command=cmd).pack(side="left", padx=2)
        ttk.Separator(toolbar, orient="vertical").pack(side="left", fill="y", padx=6)
        ttk.Button(toolbar, text=self.tr.t("play"), command=self.play).pack(side="left", padx=2)
        ttk.Button(toolbar, text=self.tr.t("stop"), command=self.stop).pack(side="left", padx=2)
        ttk.Checkbutton(toolbar, text=self.tr.t("loop"), variable=self.loop_var).pack(side="left", padx=2)
        ttk.Button(toolbar, text=self.tr.t("undo"), command=self.undo_action).pack(side="left", padx=(12, 2))
        ttk.Button(toolbar, text=self.tr.t("redo"), command=self.redo_action).pack(side="left", padx=2)

        settings = ttk.Frame(outer, padding=(6, 2))
        settings.pack(fill="x")
        ttk.Label(settings, text=self.tr.t("tempo")).pack(side="left")
        tempo = ttk.Spinbox(settings, from_=20, to=400, width=6, textvariable=self.tempo_var, command=self.apply_project_settings)
        tempo.pack(side="left", padx=(3, 10))
        tempo.bind("<FocusOut>", lambda _e: self.apply_project_settings())
        tempo.bind("<Return>", lambda _e: self.apply_project_settings())
        ttk.Label(settings, text=self.tr.t("key")).pack(side="left")
        key = ttk.Combobox(settings, width=4, textvariable=self.key_var, values=["C","C#","D","Eb","E","F","F#","G","Ab","A","Bb","B"], state="readonly")
        key.pack(side="left", padx=(3, 2))
        key.bind("<<ComboboxSelected>>", lambda _e: self.apply_project_settings())
        mode = ttk.Combobox(settings, width=7, textvariable=self.mode_var, values=["major", "minor"], state="readonly")
        mode.pack(side="left", padx=(0, 10))
        mode.bind("<<ComboboxSelected>>", lambda _e: self.apply_project_settings())
        meter_num = ttk.Spinbox(settings, from_=1, to=32, width=3, textvariable=self.meter_num_var, command=self.apply_project_settings)
        meter_num.pack(side="left")
        meter_num.bind("<FocusOut>", lambda _e: self.apply_project_settings())
        meter_num.bind("<Return>", lambda _e: self.apply_project_settings())
        ttk.Label(settings, text="/").pack(side="left")
        meter_den = ttk.Combobox(settings, width=3, textvariable=self.meter_den_var, values=["1", "2", "4", "8", "16"], state="readonly")
        meter_den.pack(side="left", padx=(0, 10))
        meter_den.bind("<<ComboboxSelected>>", lambda _e: self.apply_project_settings())
        ttk.Label(settings, text=self.tr.t("track")).pack(side="left")
        self.track_combo = ttk.Combobox(settings, width=14, textvariable=self.track_var, state="readonly")
        self.track_combo.pack(side="left", padx=(3, 4))
        self.track_combo.bind("<<ComboboxSelected>>", lambda _e: self.on_track_changed())
        ttk.Button(settings, text="+", width=3, command=self.add_track).pack(side="left")
        ttk.Label(settings, text=self.tr.t("instrument")).pack(side="left", padx=(10, 0))
        self.instrument_combo = ttk.Combobox(settings, width=18, textvariable=self.instrument_var, state="readonly", values=list(INSTRUMENTS))
        self.instrument_combo.pack(side="left", padx=3)
        self.instrument_combo.bind("<<ComboboxSelected>>", lambda _e: self.apply_track_settings())

        main = ttk.PanedWindow(outer, orient="horizontal")
        main.pack(fill="both", expand=True, padx=6, pady=4)

        side = ttk.Frame(main, width=310)
        main.add(side, weight=0)
        theory_head = ttk.Frame(side)
        theory_head.pack(fill="x", pady=(0, 3))
        ttk.Label(theory_head, text=self.tr.t("suggestions"), font=("TkDefaultFont", 10, "bold")).pack(side="left")
        ttk.Button(theory_head, text=self.tr.t("theory_library"), command=self.open_theory_library).pack(side="right")
        pack_row = ttk.Frame(side)
        pack_row.pack(fill="x", pady=2)
        self.pack_combo = ttk.Combobox(pack_row, textvariable=self.pack_var, state="readonly", width=30)
        self.pack_combo.pack(side="left", fill="x", expand=True)
        self.pack_combo.bind("<<ComboboxSelected>>", lambda _e: self.on_pack_changed())
        ttk.Button(pack_row, text="+", width=3, command=self.add_theory_pack).pack(side="left", padx=(3, 0))
        ttk.Label(side, textvariable=self.pack_scope_var, wraplength=290, foreground="#555").pack(fill="x", pady=(0, 2))

        self.suggestion_list = tk.Listbox(side, height=7, exportselection=False, activestyle="dotbox")
        self.suggestion_list.pack(fill="x", pady=3)
        self.suggestion_list.bind("<<ListboxSelect>>", lambda _e: self.update_suggestion_reason())
        self.reason_text = tk.Text(side, height=8, wrap="word", relief="solid", borderwidth=1)
        self.reason_text.pack(fill="both", expand=False, pady=3)
        self.reason_text.configure(state="disabled")
        ttk.Button(side, text=self.tr.t("place_chord"), command=self.place_selected_suggestion).pack(fill="x", pady=3)
        ttk.Label(side, text=self.tr.t("delete_note_help"), wraplength=290, foreground="#555").pack(fill="x", pady=(8, 2))

        roll_frame = ttk.Frame(main)
        main.add(roll_frame, weight=1)
        self.piano_roll = PianoRoll(roll_frame, self)
        self.piano_roll.pack(fill="both", expand=True)

        status = ttk.Label(outer, textvariable=self.status_var, anchor="w", padding=(6, 3))
        status.pack(fill="x")

        self.bind_all("<Control-z>", lambda _e: self.undo_action())
        self.bind_all("<Control-y>", lambda _e: self.redo_action())
        self.bind_all("<Control-s>", lambda _e: self.save_project())
        self.bind_all("<Delete>", lambda _e: self.piano_roll.delete_selected())

    def pack_display_name(self, pack: TheoryPack) -> str:
        origin = self.tr.t("official_pack") if pack.official else self.tr.t("external_pack")
        return f"{pack.name} — {origin}"

    def refresh_pack_list(self) -> None:
        names = [self.pack_display_name(p) for p in self.packs]
        self.pack_combo.configure(values=names)
        if self.active_pack in self.packs:
            self.pack_var.set(names[self.packs.index(self.active_pack)])
        elif names:
            self.active_pack = self.packs[0]
            self.pack_var.set(names[0])
        if self.active_pack is not None:
            origin = self.tr.t("official_pack") if self.active_pack.official else self.tr.t("external_pack")
            self.pack_scope_var.set(f"{origin}: {self.active_pack.scope_note}")
        else:
            self.pack_scope_var.set("")

    def refresh_track_list(self) -> None:
        names = [t.name for t in self.project.tracks]
        self.track_combo.configure(values=names)
        if names and self.track_var.get() not in names:
            self.track_var.set(names[0])
        track = self.selected_track()
        self.instrument_var.set(track.instrument)

    def refresh_all(self) -> None:
        self.tempo_var.set(f"{self.project.tempo:g}")
        self.key_var.set(self.project.key_tonic)
        self.mode_var.set(self.project.key_mode)
        self.meter_num_var.set(str(self.project.time_signature[0]))
        self.meter_den_var.set(str(self.project.time_signature[1]))
        self.refresh_pack_list()
        self.refresh_track_list()
        self.refresh_suggestions()
        self.piano_roll.redraw()

    def selected_track(self) -> Track:
        if not self.project.tracks:
            return self.project.add_track()
        name = self.track_var.get()
        for track in self.project.tracks:
            if track.name == name:
                return track
        self.track_var.set(self.project.tracks[0].name)
        return self.project.tracks[0]

    def mark_dirty(self) -> None:
        self.status_var.set(f"{self.project.name} — {self.tr.t('edited')}")

    def apply_project_settings(self) -> None:
        try:
            tempo = float(self.tempo_var.get())
        except ValueError:
            tempo = self.project.tempo
            self.tempo_var.set(f"{tempo:g}")
        if 20 <= tempo <= 400 and tempo != self.project.tempo:
            self.undo.checkpoint(self.project)
            self.project.tempo = tempo
        key = self.key_var.get() or "C"
        mode = self.mode_var.get() or "major"
        if key != self.project.key_tonic or mode != self.project.key_mode:
            self.undo.checkpoint(self.project)
            self.project.key_tonic = key
            self.project.key_mode = mode
        try:
            meter = (int(self.meter_num_var.get()), int(self.meter_den_var.get()))
        except ValueError:
            meter = self.project.time_signature
        if meter[0] < 1 or meter[0] > 32 or meter[1] not in (1, 2, 4, 8, 16):
            meter = self.project.time_signature
            self.meter_num_var.set(str(meter[0]))
            self.meter_den_var.set(str(meter[1]))
        if meter != self.project.time_signature:
            self.undo.checkpoint(self.project)
            self.project.time_signature = meter
        self.refresh_suggestions()
        self.piano_roll.redraw()

    def apply_track_settings(self) -> None:
        track = self.selected_track()
        instrument = self.instrument_var.get()
        if instrument in INSTRUMENTS and instrument != track.instrument:
            self.undo.checkpoint(self.project)
            track.instrument = instrument
            self.mark_dirty()

    def on_track_changed(self) -> None:
        self.instrument_var.set(self.selected_track().instrument)
        self.piano_roll.selected_note_id = None
        self.piano_roll.redraw()

    def add_track(self) -> None:
        self.undo.checkpoint(self.project)
        track = self.project.add_track()
        self.refresh_track_list()
        self.track_var.set(track.name)
        self.on_track_changed()
        self.mark_dirty()

    def refresh_suggestions(self) -> None:
        pack = self.active_pack
        self.suggestion_list.delete(0, "end")
        self.suggestions = []
        if pack is None:
            return
        current = self.project.chord_progression[-1].roman if self.project.chord_progression else "START"
        try:
            self.suggestions = suggest_next_chords(pack, self.project.key_tonic, self.project.key_mode, current, limit=8)
        except ValueError as exc:
            self.status_var.set(str(exc))
        for s in self.suggestions:
            self.suggestion_list.insert("end", f"{s.roman}  [{s.function}]  {s.rule_id}")
        if self.suggestions:
            self.suggestion_list.selection_set(0)
        self.update_suggestion_reason()

    def update_suggestion_reason(self) -> None:
        selection = self.suggestion_list.curselection()
        text = ""
        if selection and 0 <= selection[0] < len(self.suggestions):
            s = self.suggestions[selection[0]]
            text = f"{s.roman} — {s.reason}\n\n{self.tr.t('rule')}: {s.rule_id}\n{self.tr.t('source')}: {s.source}"
        self.reason_text.configure(state="normal")
        self.reason_text.delete("1.0", "end")
        self.reason_text.insert("1.0", text)
        self.reason_text.configure(state="disabled")

    def place_selected_suggestion(self) -> None:
        selection = self.suggestion_list.curselection()
        if not selection or not (0 <= selection[0] < len(self.suggestions)) or self.active_pack is None:
            return
        suggestion = self.suggestions[selection[0]]
        existing = {c.bar for c in self.project.chord_progression}
        bar = 0
        while bar in existing:
            bar += 1
        self.undo.checkpoint(self.project)
        self.project.chord_progression.append(ChordEvent(bar=bar, roman=suggestion.roman))
        self.project.chord_progression.sort(key=lambda c: c.bar)
        track = self.project.tracks[0] if self.project.tracks else self.project.add_track("コード", "additive_keys")
        start = bar * self.project.beats_per_bar()
        for pitch in roman_chord_midi_notes(self.active_pack, self.project.key_tonic, self.project.key_mode, suggestion.roman, octave=4):
            track.add_note(Note(pitch=pitch, start=start, duration=self.project.beats_per_bar(), velocity=72))
        self.mark_dirty()
        self.refresh_suggestions()
        self.piano_roll.redraw()

    def on_pack_changed(self) -> None:
        idx = self.pack_combo.current()
        if 0 <= idx < len(self.packs):
            self.active_pack = self.packs[idx]
            self.refresh_pack_list()
            self.refresh_suggestions()

    def add_theory_pack(self) -> None:
        filename = filedialog.askopenfilename(
            parent=self,
            title=self.tr.t("add_theory_pack"),
            filetypes=[("Riron theory pack", "*.json"), ("All files", "*")],
        )
        if not filename:
            return
        try:
            pack = load_packs([filename])[0]
            if any(existing.pack_id == pack.pack_id for existing in self.packs):
                raise TheoryPackError(f"理論パック id が重複しています: {pack.pack_id}")
            self.packs.append(pack)
            self.active_pack = pack
            self.refresh_pack_list()
            self.refresh_suggestions()
            self.status_var.set(f"{self.tr.t('added')}: {self.pack_display_name(pack)}")
        except Exception as exc:
            messagebox.showerror("Riron", str(exc), parent=self)

    def open_theory_library(self) -> None:
        win = tk.Toplevel(self)
        win.title(self.tr.t("theory_library"))
        win.geometry("760x560")
        top = ttk.Frame(win, padding=6)
        top.pack(fill="x")
        ttk.Label(top, text=self.tr.t("search")).pack(side="left")
        query_var = tk.StringVar()
        entry = ttk.Entry(top, textvariable=query_var, width=36)
        entry.pack(side="left", padx=4, fill="x", expand=True)
        paned = ttk.PanedWindow(win, orient="horizontal")
        paned.pack(fill="both", expand=True, padx=6, pady=6)
        listbox = tk.Listbox(paned, width=34, exportselection=False)
        paned.add(listbox, weight=0)
        detail = tk.Text(paned, wrap="word")
        paned.add(detail, weight=1)
        entries = []

        def rebuild(*_args) -> None:
            nonlocal entries
            entries = search_theory(self.packs, query_var.get())
            listbox.delete(0, "end")
            for item in entries:
                origin = self.tr.t("official_short") if item.official else self.tr.t("external_short")
                listbox.insert("end", f"{item.category} / {item.title} [{origin}]")
            if entries:
                listbox.selection_set(0)
                show()

        def show(_event=None) -> None:
            sel = listbox.curselection()
            if not sel or sel[0] >= len(entries):
                return
            item = entries[sel[0]]
            facts = "\n".join(f"・{fact}" for fact in item.facts)
            detail.configure(state="normal")
            detail.delete("1.0", "end")
            detail.insert("1.0", f"{item.title}\n\n分類: {item.category}\n出典区分: {item.display_source()}\nID: {item.id}\n\n{item.summary}\n\n{facts}")
            detail.configure(state="disabled")

        entry.bind("<KeyRelease>", rebuild)
        listbox.bind("<<ListboxSelect>>", show)
        rebuild()

    def replace_project(self, project: Project, path: Path | None = None, warnings: list[str] | None = None) -> None:
        self.stop()
        self.project = project
        self.project_path = path
        self.undo.clear()
        self.piano_roll.selected_note_id = None
        self.refresh_all()
        if warnings:
            messagebox.showwarning(self.tr.t("warnings"), "\n".join(warnings), parent=self)
        self.status_var.set(f"{project.name} — {self.tr.t('status_ready')}")

    def new_project(self) -> None:
        self.replace_project(self._initial_project())

    def open_project_dialog(self) -> None:
        filename = filedialog.askopenfilename(parent=self, filetypes=[("Riron project", "*.riron.json *.json"), ("All files", "*")])
        if filename:
            self.open_project(Path(filename))

    def open_project(self, path: Path, initial: bool = False) -> None:
        try:
            project, warnings = Project.load(path)
        except Exception as exc:
            if not initial:
                messagebox.showerror("Riron", str(exc), parent=self)
            return
        if initial:
            self.project = project
            self.project_path = path
        else:
            self.replace_project(project, path, warnings)

    def save_project(self) -> None:
        if self.project_path is None:
            self.save_project_as()
            return
        try:
            self.project.save(self.project_path)
            self.status_var.set(f"{self.tr.t('saved')}: {self.project_path}")
        except Exception as exc:
            messagebox.showerror("Riron", str(exc), parent=self)

    def save_project_as(self) -> None:
        filename = filedialog.asksaveasfilename(parent=self, defaultextension=".riron.json", filetypes=[("Riron project", "*.riron.json")])
        if filename:
            self.project_path = Path(filename)
            self.save_project()

    def import_midi_dialog(self) -> None:
        filename = filedialog.askopenfilename(parent=self, filetypes=[("MIDI", "*.mid *.midi"), ("All files", "*")])
        if not filename:
            return
        try:
            warnings: list[str] = []
            project = read_midi(filename, warnings)
            if not project.tracks:
                project.add_track()
            self.replace_project(project, None, warnings)
        except MIDIError as exc:
            messagebox.showerror("MIDI", str(exc), parent=self)

    def export_midi_dialog(self) -> None:
        filename = filedialog.asksaveasfilename(parent=self, defaultextension=".mid", filetypes=[("MIDI", "*.mid")])
        if filename:
            try:
                write_midi(self.project, filename)
                self.status_var.set(f"MIDI書出: {filename}")
            except Exception as exc:
                messagebox.showerror("MIDI", str(exc), parent=self)

    def export_wav_dialog(self) -> None:
        filename = filedialog.asksaveasfilename(parent=self, defaultextension=".wav", filetypes=[("WAV", "*.wav")])
        if filename:
            try:
                info = write_wav(self.project, filename)
                self.status_var.set(f"WAV書出: {filename} ({info['seconds']:.2f}s)")
            except Exception as exc:
                messagebox.showerror("WAV", str(exc), parent=self)

    def play(self) -> None:
        self.stop()
        try:
            self.player = StreamPlayer(self.project, loop=self.loop_var.get())
            self.player.start()
            self.status_var.set(self.tr.t("playing"))
            self.after(80, self.update_playhead)
        except (PlaybackUnavailable, ValueError, MemoryError) as exc:
            self.player = None
            self.status_var.set(str(exc))
            messagebox.showwarning("Riron", self.tr.t("audio_unavailable") + "\n\n" + str(exc), parent=self)

    def stop(self) -> None:
        if self.player is not None:
            self.player.stop()
            self.player = None

    def update_playhead(self) -> None:
        if self.player is None:
            return
        self.piano_roll.redraw()
        if self.player.is_playing:
            self.after(120, self.update_playhead)
        else:
            self.stop()
            self.status_var.set(self.tr.t("stopped"))

    def undo_action(self):
        data = self.undo.undo(self.project)
        if data is not None:
            warnings: list[str] = []
            self.project = Project.from_dict(data, warnings)
            self.refresh_all()
            self.status_var.set(self.tr.t("undo"))
        return "break"

    def redo_action(self):
        data = self.undo.redo(self.project)
        if data is not None:
            warnings: list[str] = []
            self.project = Project.from_dict(data, warnings)
            self.refresh_all()
            self.status_var.set(self.tr.t("redo"))
        return "break"

    def on_close(self) -> None:
        self.stop()
        self.destroy()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Riron stage-1 workstation")
    parser.add_argument("project", nargs="?", help="open a .riron.json project")
    parser.add_argument("--lang", choices=available_languages(), default="ja")
    parser.add_argument("--smoke", action="store_true", help="create the UI, verify startup, then exit")
    args = parser.parse_args(argv)
    app = RironApp(language=args.lang, project_path=args.project)
    if args.smoke:
        app.update_idletasks()
        app.update()
        print("startup-ok")
        app.destroy()
        return 0
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
