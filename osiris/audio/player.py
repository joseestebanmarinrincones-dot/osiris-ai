from __future__ import annotations

import threading
import time
from dataclasses import dataclass

import miniaudio
import numpy as np
import sounddevice as sd
from PySide6.QtCore import QObject, Signal

from . import devices

SAMPLE_RATE = 44100


@dataclass
class AudioClip:
    samples: np.ndarray  # float32, forma (frames, canales)
    samplerate: int = SAMPLE_RATE

    @property
    def duration(self) -> float:
        if self.samplerate <= 0:
            return 0.0
        return len(self.samples) / self.samplerate


def clip_from_bytes(data: bytes, samplerate: int = SAMPLE_RATE) -> AudioClip:
    """Decodifica MP3/WAV/OGG a float32 mono con miniaudio."""
    decoded = miniaudio.decode(
        data,
        output_format=miniaudio.SampleFormat.SIGNED16,
        nchannels=1,
        sample_rate=samplerate,
    )
    samples = np.frombuffer(decoded.samples, dtype=np.int16).astype(np.float32) / 32768.0
    return AudioClip(samples=samples.reshape(-1, 1), samplerate=decoded.sample_rate)


def clip_from_file(path: str, samplerate: int = SAMPLE_RATE) -> AudioClip:
    with open(path, "rb") as handle:
        return clip_from_bytes(handle.read(), samplerate=samplerate)


def silence(seconds: float, samplerate: int = SAMPLE_RATE) -> AudioClip:
    frames = max(1, int(seconds * samplerate))
    return AudioClip(samples=np.zeros((frames, 1), dtype=np.float32), samplerate=samplerate)


def concat_clips(clips: list[AudioClip], gap: float = 0.16) -> AudioClip:
    if not clips:
        return silence(0.1)
    gap_clip = silence(gap, clips[0].samplerate)
    pieces: list[np.ndarray] = []
    for i, clip in enumerate(clips):
        if i:
            pieces.append(gap_clip.samples)
        piece = clip.samples
        if piece.ndim == 1:
            piece = piece.reshape(-1, 1)
        if clip.samplerate != clips[0].samplerate:
            # No debería ocurrir: todas las síntesis se normalizan a 44.1 kHz.
            piece = resample_float(piece, clip.samplerate, clips[0].samplerate)
        pieces.append(piece)
    return AudioClip(samples=np.concatenate(pieces, axis=0), samplerate=clips[0].samplerate)


def resample_float(samples: np.ndarray, source: int, target: int) -> np.ndarray:
    if source == target or len(samples) == 0:
        return samples
    if samples.ndim == 1:
        samples = samples.reshape(-1, 1)
    frames = int(round(len(samples) * target / source))
    if frames <= 0:
        return np.zeros((0, samples.shape[1]), dtype=np.float32)
    positions = np.arange(frames, dtype=np.float64) * source / target
    lower = np.floor(positions).astype(np.int64)
    upper = np.minimum(lower + 1, len(samples) - 1)
    frac = (positions - lower).reshape(-1, 1)
    out = samples[lower] * (1.0 - frac) + samples[upper] * frac
    return out.astype(np.float32)


def _chime(name: str, samplerate: int = SAMPLE_RATE) -> AudioClip:
    duration = 0.62
    frames = int(duration * samplerate)
    t = np.arange(frames, dtype=np.float32) / samplerate
    envelope = np.minimum(1.0, t / 0.02) * np.exp(-t * 3.2)
    if name == "error":
        freq = 320 - 120 * (t / duration)
        wave = np.sin(2 * np.pi * freq * t) * 0.4
    elif name == "done":
        freq = 1320
        wave = np.sin(2 * np.pi * freq * t) * 0.26
    else:
        # Barrido ascendente tipo reactor.
        freq = 620 + 880 * np.minimum(1.0, t / 0.28)
        wave = (
            np.sin(2 * np.pi * freq * t) * 0.32
            + np.sin(2 * np.pi * freq * 2.01 * t) * 0.08
        )
    audio = (wave * envelope).astype(np.float32)
    return AudioClip(samples=audio.reshape(-1, 1), samplerate=samplerate)


class AudioPlayer(QObject):
    finished = Signal()
    failed = Signal(str)
    started = Signal()
    warning = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._stream: sd.OutputStream | None = None

    @property
    def is_playing(self) -> bool:
        thread = self._thread
        return bool(thread and thread.is_alive())

    def stop(self) -> None:
        self._stop.set()
        stream = self._stream
        if stream is not None:
            try:
                stream.abort()
            except Exception:
                pass

    def play(self, clip: AudioClip, device_index: int | None = None) -> None:
        self.stop()
        with self._lock:
            self._stop = threading.Event()
            stop = self._stop
        self._thread = threading.Thread(
            target=self._play_worker,
            args=(clip, device_index, stop),
            daemon=True,
            name="osiris-audio-player",
        )
        self._thread.start()

    def play_chime(self, name: str = "wake", device_index: int | None = None) -> None:
        self.play(_chime(name), device_index)

    def _play_worker(self, clip: AudioClip, device_index: int | None, stop: threading.Event) -> None:
        last_error: Exception | None = None
        attempts = _output_attempts(clip, device_index)
        warned_fallback = False
        for device, rate, channels in attempts:
            if stop.is_set():
                return
            if device_index is not None and device is None and not warned_fallback:
                warned_fallback = True
                self.warning.emit(
                    "La salida elegida no admite el formato de audio; usé la salida predeterminada."
                )
            try:
                samples = _prepare_samples(clip, rate, channels)
                with sd.OutputStream(
                    device=device,
                    samplerate=rate,
                    channels=channels,
                    dtype="float32",
                ) as stream:
                    with self._lock:
                        self._stream = stream
                    self.started.emit()
                    block = 1024
                    for start in range(0, len(samples), block):
                        if stop.is_set():
                            break
                        stream.write(samples[start : start + block])
                    try:
                        stream.stop()
                    except Exception:
                        pass
                with self._lock:
                    self._stream = None
                if stop.is_set():
                    return
                self.finished.emit()
                return
            except Exception as exc:
                last_error = exc
                with self._lock:
                    self._stream = None
                if stop.is_set():
                    return
        if last_error is not None:
            self.failed.emit(f"No pude reproducir el audio: {last_error}")
        else:
            self.failed.emit(
                "No encontré un formato de audio compatible con la salida seleccionada."
            )


def _device_info(device: int | None) -> dict:
    try:
        if device is None:
            return dict(sd.query_devices(kind="output"))
        return dict(sd.query_devices(device))
    except Exception:
        return {}


def _output_attempts(clip: AudioClip, device_index: int | None) -> list[tuple[int | None, int, int]]:
    """Formatos (dispositivo, frecuencia, canales) probables para la salida elegida."""
    devices_to_try: list[int | None] = [device_index]
    if device_index is not None:
        devices_to_try.append(None)
    attempts: list[tuple[int | None, int, int]] = []
    for device in devices_to_try:
        info = _device_info(device)
        try:
            default_rate = int(float(info.get("default_samplerate") or 48000))
        except Exception:
            default_rate = 48000
        try:
            max_channels = int(info.get("max_output_channels") or 2)
        except Exception:
            max_channels = 2
        channel_options = []
        for value in (min(2, max(1, max_channels)), 1):
            if value not in channel_options:
                channel_options.append(value)
        rate_options = []
        for value in (default_rate, 48000, 44100, clip.samplerate, 32000, 96000):
            if value > 0 and value not in rate_options:
                rate_options.append(value)
        for channels in channel_options:
            for rate in rate_options:
                try:
                    sd.check_output_settings(
                        device=device,
                        samplerate=rate,
                        channels=channels,
                        dtype="float32",
                    )
                except Exception:
                    continue
                candidate = (device, rate, channels)
                if candidate not in attempts:
                    attempts.append(candidate)
    return attempts


def _prepare_samples(clip: AudioClip, rate: int, channels: int) -> np.ndarray:
    samples = np.asarray(clip.samples, dtype=np.float32)
    if samples.ndim == 1:
        samples = samples.reshape(-1, 1)
    if clip.samplerate != rate:
        samples = resample_float(samples, clip.samplerate, rate)
    if channels == 2 and samples.shape[1] == 1:
        samples = np.repeat(samples, 2, axis=1)
    elif channels == 1 and samples.shape[1] > 1:
        samples = samples.mean(axis=1, keepdims=True)
    return samples


def play_preview(clip: AudioClip, device_index: int | None = None, seconds: float | None = None) -> None:
    """Reproducción simple bloqueante, para utilidades y pruebas."""
    if seconds:
        clip = AudioClip(
            clip.samples[: int(seconds * clip.samplerate)],
            clip.samplerate,
        )
    attempts = _output_attempts(clip, device_index)
    last_error: Exception | None = None
    for device, rate, channels in attempts:
        try:
            samples = _prepare_samples(clip, rate, channels)
            with sd.OutputStream(
                device=device,
                samplerate=rate,
                channels=channels,
                dtype="float32",
            ) as stream:
                stream.write(samples)
            time.sleep(0.02)
            return
        except Exception as exc:
            last_error = exc
    if len(clip.samples) == 0:
        return
    raise RuntimeError(last_error or "No hay una salida de audio compatible.")
