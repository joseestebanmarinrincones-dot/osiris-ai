from __future__ import annotations

import io
import json
import queue
import shutil
import threading
import time
import wave
import zipfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import requests
import sounddevice as sd
from PySide6.QtCore import QObject, Signal

from ..config import Settings
from ..logging_setup import setup_logging
from ..paths import models_dir
from ..textutils import contains_wake, strip_wake
from . import devices

log = setup_logging()

TARGET_RATE = 16000
DEFAULT_END_SILENCE_MS = 2600
MAX_QUESTION_SECONDS = 20.0
MAX_QUESTION_BYTES = TARGET_RATE * 2 * int(MAX_QUESTION_SECONDS)


@dataclass(frozen=True)
class VoskModelInfo:
    key: str
    dirname: str
    url: str
    label: str
    download_mb: int


VOSK_MODELS: dict[str, VoskModelInfo] = {
    "small": VoskModelInfo(
        key="small",
        dirname="vosk-model-small-es-0.42",
        url="https://alphacephei.com/vosk/models/vosk-model-small-es-0.42.zip",
        label="Rápido (40 MB)",
        download_mb=38,
    ),
    "full": VoskModelInfo(
        key="full",
        dirname="vosk-model-es-0.42",
        url="https://alphacephei.com/vosk/models/vosk-model-es-0.42.zip",
        label="Preciso (1,4 GB)",
        download_mb=1416,
    ),
}


def model_path(kind: str) -> Path:
    info = VOSK_MODELS.get(kind, VOSK_MODELS["small"])
    return models_dir() / info.dirname


def model_is_ready(kind: str) -> bool:
    path = model_path(kind)
    if not path.is_dir():
        return False
    return any((path / name).exists() for name in ("am", "conf", "graph", "ivector"))


def ensure_vosk_model(
    kind: str = "small",
    progress=None,
    cancel: threading.Event | None = None,
) -> Path:
    """Descarga y descomprime el modelo de Vosk si hace falta."""
    info = VOSK_MODELS.get(kind, VOSK_MODELS["small"])
    dest = model_path(info.key)
    if model_is_ready(info.key):
        return dest

    dest.parent.mkdir(parents=True, exist_ok=True)
    archive = dest.parent / f"{info.dirname}.zip"
    part = dest.parent / f"{info.dirname}.zip.part"
    extract_root = dest.parent / f".extract-{info.dirname}"
    if extract_root.exists():
        shutil.rmtree(extract_root, ignore_errors=True)
    extract_root.mkdir(parents=True, exist_ok=True)

    try:
        if archive.exists() and archive.stat().st_size > 5_000_000:
            log.info("Usando modelo Vosk descargado previamente: %s", archive)
        else:
            if progress:
                progress(0, f"Descargando modelo de voz ({info.download_mb} MB)…")
            if part.exists():
                part.unlink()
            with requests.get(info.url, stream=True, timeout=60) as response:
                response.raise_for_status()
                total = int(response.headers.get("Content-Length") or 0)
                downloaded = 0
                with open(part, "wb") as handle:
                    for chunk in response.iter_content(chunk_size=1024 * 512):
                        if cancel is not None and cancel.is_set():
                            raise RuntimeError("Descarga cancelada.")
                        if not chunk:
                            continue
                        handle.write(chunk)
                        downloaded += len(chunk)
                        if progress:
                            percent = int(downloaded * 100 / total) if total else 0
                            progress(percent, f"Descargando modelo de voz… {downloaded // (1024 * 1024)} MB")
            part.replace(archive)

        if progress:
            progress(100, "Descomprimiendo modelo de voz…")
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(extract_root)
        extracted = extract_root / info.dirname
        if not extracted.exists():
            candidates = [p for p in extract_root.iterdir() if p.is_dir()]
            if not candidates:
                raise RuntimeError("El ZIP del modelo no contiene una carpeta válida.")
            extracted = candidates[0]
        if dest.exists():
            shutil.rmtree(dest, ignore_errors=True)
        shutil.move(str(extracted), str(dest))
        if not model_is_ready(info.key):
            raise RuntimeError("El modelo descargado está incompleto.")
        if progress:
            progress(100, "Modelo de voz listo.")
        return dest
    finally:
        shutil.rmtree(extract_root, ignore_errors=True)
        try:
            if part.exists():
                part.unlink()
        except OSError:
            pass


def _wav_bytes(pcm: bytes, rate: int = TARGET_RATE) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(pcm)
    return buffer.getvalue()


def _resample_int16(pcm: np.ndarray, source_rate: int) -> np.ndarray:
    if source_rate == TARGET_RATE or len(pcm) == 0:
        return pcm.astype(np.int16, copy=False)
    frames = max(1, int(round(len(pcm) * TARGET_RATE / source_rate)))
    positions = np.linspace(0, len(pcm) - 1, frames, dtype=np.float64)
    values = np.interp(positions, np.arange(len(pcm)), pcm.astype(np.float32))
    return values.astype(np.int16)


class WakeEngine(QObject):
    wake_detected = Signal()
    question_ready = Signal(str, bytes)
    level_changed = Signal(float)
    status_changed = Signal(str)
    error = Signal(str)
    model_progress = Signal(int, str)
    listening_changed = Signal(bool)

    def __init__(self, settings: Settings, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._paused = threading.Event()
        self._manual = threading.Event()
        self._lock = threading.Lock()
        self._state = "idle"
        self._queue: queue.Queue = queue.Queue(maxsize=120)
        self._last_question: tuple[str, bytes] | None = None

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._paused.clear()
        self._manual.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="osiris-wake")
        self._thread.start()

    def stop(self, wait: bool = True) -> None:
        self._stop.set()
        thread = self._thread
        if wait and thread and thread.is_alive():
            thread.join(timeout=4.0)
        self._thread = None

    def pause(self) -> None:
        self._paused.set()
        self._flush_queue()

    def resume(self) -> None:
        self._flush_queue()
        self._paused.clear()
        self._state = "idle"
        self.listening_changed.emit(False)

    def listen_now(self) -> None:
        self._paused.clear()
        self._manual.set()
        self.start()

    def _flush_queue(self) -> None:
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break

    def _emit_status(self, text: str) -> None:
        self.status_changed.emit(text)

    def _run(self) -> None:
        stream: sd.InputStream | None = None
        try:
            from vosk import KaldiRecognizer, Model, SetLogLevel

            SetLogLevel(-1)
            kind = self.settings.stt_model if self.settings.stt_model in VOSK_MODELS else "small"
            self._emit_status("Preparando oído…")
            if not model_is_ready(kind):
                self.model_progress.emit(0, "Descargando modelo de voz…")
                ensure_vosk_model(
                    kind,
                    progress=lambda percent, message: self.model_progress.emit(percent, message),
                    cancel=self._stop,
                )
            if self._stop.is_set():
                return
            self._emit_status("Cargando modelo de voz…")
            model = Model(str(model_path(kind)))
            recognizer = KaldiRecognizer(model, TARGET_RATE)
            recognizer.SetWords(False)

            input_index = devices.resolve_device(
                self.settings.input_device,
                self.settings.input_device_name,
                "input",
            )
            samplerate = devices.capture_samplerate(input_index)
            channels = 1
            try:
                stream = sd.InputStream(
                    device=input_index,
                    samplerate=samplerate,
                    channels=1,
                    dtype="int16",
                    blocksize=max(240, int(samplerate * 0.03)),
                    callback=self._on_audio,
                    finished_callback=lambda: None,
                )
                stream.start()
            except Exception:
                channels = 2
                stream = sd.InputStream(
                    device=input_index,
                    samplerate=samplerate,
                    channels=2,
                    dtype="int16",
                    blocksize=max(240, int(samplerate * 0.03)),
                    callback=self._on_audio,
                )
                stream.start()

            log.info(
                "Micrófono abierto: idx=%s rate=%s channels=%s",
                input_index,
                samplerate,
                channels,
            )
            self._emit_status("En espera")
            end_silence = max(
                1.2,
                min(6.0, (self.settings.end_silence_ms or DEFAULT_END_SILENCE_MS) / 1000.0),
            )
            noise_floor = 0.006
            calibrated: list[float] = []
            state = "idle"
            finals: list[str] = []
            partial = ""
            question_pcm = bytearray()
            pre_roll = bytearray()
            listen_started = 0.0
            last_voice = 0.0
            last_partial = ""
            last_level_emit = 0.0
            heard_speech = False

            while not self._stop.is_set():
                if self._paused.is_set():
                    self._flush_queue()
                    time.sleep(0.05)
                    continue
                try:
                    block = self._queue.get(timeout=0.1)
                except queue.Empty:
                    block = None

                now = time.monotonic()
                if block is not None:
                    raw = np.asarray(block)
                    if raw.ndim > 1:
                        if raw.shape[1] > 1:
                            raw = raw.mean(axis=1)
                        raw = raw.reshape(-1)
                    raw = raw.astype(np.int16, copy=False)
                    if len(raw) == 0:
                        continue

                    amplitude = raw.astype(np.float32) / 32768.0
                    rms = float(np.sqrt(np.mean(amplitude * amplitude) + 1e-12))
                    if len(calibrated) < 12:
                        calibrated.append(rms)
                        if len(calibrated) == 12:
                            baseline = float(np.percentile(calibrated, 50))
                            noise_floor = max(0.005, min(0.03, baseline * 3.0))
                    level = 0.0
                    if rms > 0:
                        db = 20.0 * np.log10(rms + 1e-9)
                        level = max(0.0, min(1.0, (db + 60.0) / 60.0)) ** 0.8
                    if now - last_level_emit > 0.045:
                        self.level_changed.emit(level)
                        last_level_emit = now

                    if state == "listening" and rms > noise_floor:
                        last_voice = now
                        heard_speech = True

                    pcm16 = _resample_int16(raw, samplerate)
                    if pcm16.size == 0:
                        continue
                    payload = pcm16.tobytes()

                    if state == "idle":
                        pre_roll.extend(payload)
                        if len(pre_roll) > TARGET_RATE:
                            pre_roll = pre_roll[-TARGET_RATE:]
                    else:
                        question_pcm.extend(payload)
                        if len(question_pcm) > MAX_QUESTION_BYTES:
                            del question_pcm[: len(question_pcm) - MAX_QUESTION_BYTES]

                    accepted = recognizer.AcceptWaveform(payload)
                    if accepted:
                        text = str(json.loads(recognizer.Result()).get("text", "")).strip()
                        partial = ""
                        if text:
                            if state == "idle":
                                if contains_wake(text, self.settings.wake_word):
                                    self._enter_listening()
                                    state = "listening"
                                    finals = []
                                    question_pcm = bytearray(pre_roll[-TARGET_RATE:])
                                    listen_started = now
                                    last_voice = now
                                    last_partial = ""
                                    heard_speech = True
                                    finals.append(text)
                            else:
                                finals.append(text)
                                last_voice = now
                    else:
                        new_partial = str(
                            json.loads(recognizer.PartialResult()).get("partial", "")
                        ).strip()
                        if new_partial != last_partial:
                            last_partial = new_partial
                            partial = new_partial
                            if state == "listening" and new_partial:
                                last_voice = now

                    if state == "idle" and partial and contains_wake(partial, self.settings.wake_word):
                        self._enter_listening()
                        state = "listening"
                        finals = []
                        question_pcm = bytearray(pre_roll[-TARGET_RATE:])
                        listen_started = now
                        last_voice = now
                        last_partial = partial
                        heard_speech = True

                if self._manual.is_set() and state == "idle":
                    self._manual.clear()
                    self._enter_listening()
                    state = "listening"
                    finals = []
                    partial = ""
                    question_pcm = bytearray()
                    listen_started = time.monotonic()
                    last_voice = listen_started
                    last_partial = ""
                    heard_speech = False
                    recognizer.Reset()

                if state == "listening":
                    now = time.monotonic()
                    full_text = " ".join(part for part in finals + [partial] if part).strip()
                    question = strip_wake(full_text, self.settings.wake_word)
                    elapsed = now - listen_started
                    finish = False
                    if question:
                        finish = (now - last_voice > end_silence) or (elapsed > MAX_QUESTION_SECONDS)
                    elif heard_speech:
                        # Dio al menos la palabra de activación: espera a que
                        # termine de hablar antes de cerrar el micrófono.
                        finish = (
                            now - last_voice > max(6.0, end_silence + 2.0)
                            or elapsed > MAX_QUESTION_SECONDS
                        )
                    else:
                        finish = elapsed > 7.0
                    if finish:
                        # Vosk puede tener la última frase en un resultado
                        # parcial. Forzamos su cierre para no comernos el final.
                        try:
                            tail = str(
                                json.loads(recognizer.FinalResult()).get("text", "")
                            ).strip()
                        except Exception:
                            tail = ""
                        if tail:
                            final_text = " ".join(
                                part for part in finals + [tail] if part
                            ).strip()
                        else:
                            final_text = " ".join(
                                part for part in finals + [partial] if part
                            ).strip()
                        final_question = strip_wake(final_text, self.settings.wake_word)
                        self._finish_question(final_question, question_pcm)
                        state = "idle"
                        finals = []
                        partial = ""
                        question_pcm = bytearray()
                        pre_roll = bytearray()
                        last_partial = ""
                        heard_speech = False
                        recognizer.Reset()

            self._emit_status("Detenido")
        except Exception as exc:
            log.exception("Motor de voz detenido por error")
            message = str(exc)
            if isinstance(exc, sd.PortAudioError):
                message = f"No pude abrir el micrófono. Revisa el dispositivo en Ajustes. ({exc})"
            self.error.emit(message)
            self._emit_status("Error de micrófono")
        finally:
            if stream is not None:
                try:
                    stream.stop()
                except Exception:
                    pass
                try:
                    stream.close()
                except Exception:
                    pass
            self._thread = None
            self.listening_changed.emit(False)

    def _enter_listening(self) -> None:
        self.wake_detected.emit()
        self.listening_changed.emit(True)
        self._emit_status("Escuchando…")

    def _finish_question(self, question: str, pcm: bytearray) -> None:
        data = bytes(pcm)
        if len(data) > MAX_QUESTION_BYTES:
            data = data[-MAX_QUESTION_BYTES:]
        wav = _wav_bytes(data)
        self._last_question = (question, wav)
        self.listening_changed.emit(False)
        self._emit_status("En espera")
        self.question_ready.emit(question, wav)

    def _on_audio(self, indata, frames, time_info, status) -> None:
        if status:
            log.debug("Estado del stream de audio: %s", status)
        try:
            block = np.array(indata, copy=True)
        except Exception:
            return
        try:
            self._queue.put_nowait(block)
        except queue.Full:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                pass
            try:
                self._queue.put_nowait(block)
            except queue.Full:
                pass


def decode_wav_for_gemini(wav: bytes) -> bytes:
    """Devuelve el WAV tal cual; se mantiene como punto de extensión."""
    return wav
