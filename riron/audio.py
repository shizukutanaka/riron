from __future__ import annotations

import statistics
import threading
import time
from dataclasses import dataclass

import numpy as np

from .model import Project
from .synth import render_project

try:
    import sounddevice as sd  # type: ignore
except Exception as import_error:  # optional dependency / unavailable backend
    sd = None  # type: ignore
    _SD_IMPORT_ERROR = str(import_error)
else:
    _SD_IMPORT_ERROR = None


class PlaybackUnavailable(RuntimeError):
    pass


@dataclass
class PlaybackMeasurement:
    backend: str
    sample_rate: int
    block_size: int
    callback_mean_ms: float
    callback_max_ms: float
    reported_output_latency_ms: float | None
    estimated_output_latency_ms: float | None
    device_error: str | None = None
    prerender_ms: float | None = None


class StreamPlayer:
    """Realtime playback through sounddevice using a prerendered fixed project."""

    def __init__(self, project: Project, sample_rate: int = 44_100, block_size: int = 256, loop: bool = False):
        self.project = project
        self.sample_rate = sample_rate
        self.block_size = block_size
        self.loop = loop
        self.position_frame = 0
        self._lock = threading.Lock()
        self._stream = None
        self.last_error: str | None = None
        self.rendered = render_project(project, sample_rate=sample_rate)

    @property
    def total_frames(self) -> int:
        return max(1, int(len(self.rendered)))

    @property
    def is_playing(self) -> bool:
        return self._stream is not None and bool(getattr(self._stream, "active", False))

    @property
    def position_seconds(self) -> float:
        with self._lock:
            return self.position_frame / self.sample_rate

    def _callback(self, outdata, frames, time_info, status):
        if status:
            self.last_error = str(status)
        with self._lock:
            start = self.position_frame
        if start >= self.total_frames:
            if self.loop:
                start %= self.total_frames
            else:
                outdata.fill(0)
                if sd is not None:
                    raise sd.CallbackStop()
                return
        if self.loop:
            written = 0
            while written < frames:
                chunk = min(frames - written, self.total_frames - start)
                outdata[written:written + chunk] = self.rendered[start:start + chunk]
                written += chunk
                start = (start + chunk) % self.total_frames
        elif start + frames <= self.total_frames:
            outdata[:] = self.rendered[start:start + frames]
        else:
            outdata.fill(0)
            available = self.rendered[start:]
            outdata[:len(available)] = available
        with self._lock:
            self.position_frame = start if self.loop else start + frames

    def start(self) -> None:
        if sd is None:
            raise PlaybackUnavailable("sounddevice がインストールされていないか PortAudio を初期化できません")
        if self.is_playing:
            return
        with self._lock:
            self.position_frame = 0
        try:
            self._stream = sd.OutputStream(
                samplerate=self.sample_rate,
                channels=2,
                dtype="float32",
                blocksize=self.block_size,
                latency="low",
                callback=self._callback,
            )
            self._stream.start()
        except Exception as exc:
            self._stream = None
            raise PlaybackUnavailable(str(exc)) from exc

    def stop(self) -> None:
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception as exc:
                self.last_error = str(exc)

    def reported_latency_ms(self) -> float | None:
        stream = self._stream
        if stream is None:
            return None
        latency = getattr(stream, "latency", None)
        if isinstance(latency, tuple):
            return float(latency[1]) * 1000.0
        if isinstance(latency, (int, float)):
            return float(latency) * 1000.0
        return None


class NullPlayer:
    """Deterministic non-audio transport used by automated startup/scenario checks."""

    def __init__(self, project: Project, sample_rate: int = 44_100, block_size: int = 256, loop: bool = False):
        self.project = project
        self.sample_rate = sample_rate
        self.block_size = block_size
        self.loop = loop
        self.position_frame = 0
        self.playing = False
        self.rendered = render_project(project, sample_rate=sample_rate)

    @property
    def total_frames(self) -> int:
        return max(1, int(len(self.rendered)))

    def start(self) -> None:
        self.position_frame = 0
        self.playing = True

    def step(self) -> np.ndarray:
        if not self.playing:
            return np.zeros((self.block_size, 2), dtype=np.float32)
        start = self.position_frame
        if start >= self.total_frames:
            if self.loop:
                start %= self.total_frames
            else:
                self.playing = False
                return np.zeros((self.block_size, 2), dtype=np.float32)
        block = np.zeros((self.block_size, 2), dtype=np.float32)
        if self.loop:
            written = 0
            while written < self.block_size:
                chunk = min(self.block_size - written, self.total_frames - start)
                block[written:written + chunk] = self.rendered[start:start + chunk]
                written += chunk
                start = (start + chunk) % self.total_frames
        elif start < len(self.rendered):
            available = self.rendered[start:start + self.block_size]
            block[:len(available)] = available
            start += self.block_size
        self.position_frame = start
        return block

    def stop(self) -> None:
        self.playing = False


def measure_synthesis_performance(project: Project, sample_rate: int = 44_100, block_size: int = 256, blocks: int = 120) -> PlaybackMeasurement:
    """Measure stage-1 playback cost honestly as (a) one prerender and (b) realtime copy callbacks."""
    before = time.perf_counter_ns()
    rendered = render_project(project, sample_rate=sample_rate)
    prerender_ms = (time.perf_counter_ns() - before) / 1_000_000.0
    total = max(1, len(rendered))
    durations: list[float] = []
    position = 0
    out = np.zeros((block_size, 2), dtype=np.float32)
    for _ in range(blocks):
        start = position % total
        before = time.perf_counter_ns()
        if start + block_size <= total:
            out[:] = rendered[start:start + block_size]
        else:
            out.fill(0)
            first_len = total - start
            out[:first_len] = rendered[start:]
            out[first_len:] = rendered[:block_size - first_len]
        durations.append((time.perf_counter_ns() - before) / 1_000_000.0)
        position += block_size
    mean = statistics.fmean(durations)
    maximum = max(durations)
    block_ms = block_size / sample_rate * 1000.0
    return PlaybackMeasurement(
        backend="offline-measurement",
        sample_rate=sample_rate,
        block_size=block_size,
        callback_mean_ms=mean,
        callback_max_ms=maximum,
        reported_output_latency_ms=None,
        estimated_output_latency_ms=maximum + block_ms,
        prerender_ms=prerender_ms,
    )


def measure_output_latency(project: Project, sample_rate: int = 44_100, block_size: int = 256, measurement: PlaybackMeasurement | None = None) -> PlaybackMeasurement:
    synth = measurement or measure_synthesis_performance(project, sample_rate, block_size)
    if sd is None:
        detail = f": {_SD_IMPORT_ERROR}" if _SD_IMPORT_ERROR else ""
        synth.device_error = "sounddevice unavailable" + detail
        return synth
    player = StreamPlayer(project, sample_rate=sample_rate, block_size=block_size)
    try:
        player.start()
        reported = player.reported_latency_ms()
        player.stop()
        synth.backend = "sounddevice"
        synth.reported_output_latency_ms = reported
        if reported is not None:
            synth.estimated_output_latency_ms = reported + synth.callback_max_ms
    except Exception as exc:
        synth.device_error = str(exc)
    return synth
