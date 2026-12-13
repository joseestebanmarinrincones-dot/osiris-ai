from __future__ import annotations

import threading
from datetime import datetime

from PySide6.QtCore import QObject, QTimer, Signal

from .audio import devices
from .audio.player import AudioPlayer
from .audio.tts import TTSService
from .audio.wake import WakeEngine
from .brain.llm import AskResult, Brain, BrainError
from .config import Settings, save_settings
from .logging_setup import setup_logging
from .telemetry import TelemetryMonitor, TelemetrySnapshot
from .textutils import extract_image_prompt
from .tools import generate_image_pollinations

log = setup_logging()


def format_telemetry(snapshot: TelemetrySnapshot | None) -> str:
    if snapshot is None:
        return ""
    parts: list[str] = []
    cpu = f"CPU {snapshot.cpu_name or ''}: {snapshot.cpu_percent:.0f}% de uso"
    if snapshot.cpu_freq_ghz:
        cpu += f", {snapshot.cpu_freq_ghz:.1f} GHz"
    if snapshot.cpu_temp is not None:
        cpu += f", {snapshot.cpu_temp:.0f}°C"
    else:
        cpu += ", temperatura no disponible"
    parts.append(cpu)
    parts.append(
        f"RAM: {snapshot.ram_percent:.0f}% ({snapshot.ram_used_gb:.1f} de {snapshot.ram_total_gb:.1f} GB)"
    )
    if snapshot.gpu_name or snapshot.gpu_percent is not None:
        gpu = f"GPU {snapshot.gpu_name or ''}".strip()
        if snapshot.gpu_percent is not None:
            gpu += f": {snapshot.gpu_percent:.0f}% de uso"
        if snapshot.gpu_temp is not None:
            gpu += f", {snapshot.gpu_temp:.0f}°C"
        if snapshot.gpu_fan_rpm is not None:
            gpu += f", ventilador {snapshot.gpu_fan_rpm} RPM"
        elif snapshot.gpu_fan_percent is not None:
            gpu += f", ventilador {snapshot.gpu_fan_percent:.0f}%"
        if snapshot.gpu_power is not None:
            gpu += f", {snapshot.gpu_power:.0f} W"
        if snapshot.vram_used_gb is not None and snapshot.vram_total_gb is not None:
            gpu += f", VRAM {snapshot.vram_used_gb:.1f} de {snapshot.vram_total_gb:.1f} GB"
        parts.append(gpu)
    cpu_fans = [fan for fan in snapshot.fans if "cpu" in fan.name.lower()]
    if cpu_fans:
        parts.append(
            "Ventiladores de CPU: "
            + ", ".join(f"{fan.name} {fan.rpm} RPM" for fan in cpu_fans if fan.rpm)
        )
    return " · ".join(parts)


class AssistantController(QObject):
    state_changed = Signal(str)
    settings_changed = Signal(object)
    needs_settings = Signal(int, str)
    notification = Signal(str, str)

    _brain_ok = Signal(int, object)
    _brain_error = Signal(int, str)
    _tts_ok = Signal(int, object)
    _tts_error = Signal(int, str)
    _image_ok = Signal(int, str)
    _image_error = Signal(int, str)

    def __init__(self, settings: Settings, hud, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.hud = hud
        self.player = AudioPlayer(self)
        self.tts = TTSService(settings)
        self.brain = Brain(settings)
        self.wake = WakeEngine(settings, self)
        self.telemetry = TelemetryMonitor(2.0, self)
        self.history: list[dict[str, str]] = []
        self._state = "idle"
        self._generation = 0
        self._player_ctx: str | None = None
        self._shutting_down = False
        self.latest_telemetry: TelemetrySnapshot | None = None
        self._pending_user_text = ""
        self._wake_retry_count = 0

        self._wake_connect(self.wake)
        self.player.finished.connect(self._on_player_finished)
        self.player.failed.connect(self._on_player_failed)
        self.player.warning.connect(
            lambda message: self.hud.add_message("system", message)
        )
        self.telemetry.updated.connect(self._on_telemetry)
        self._brain_ok.connect(self._on_brain_ok)
        self._brain_error.connect(self._on_brain_error)
        self._tts_ok.connect(self._on_tts_ok)
        self._tts_error.connect(self._on_tts_error)
        self._image_ok.connect(self._on_image_ok)
        self._image_error.connect(self._on_image_error)

        self.hud.mic_requested.connect(self.listen_now)
        self.hud.new_conversation_requested.connect(self.clear_conversation)
        self.hud.text_submitted.connect(self.ask_text)

    # --------------------------------------------------------------- Lifecycle
    def start(self, start_audio: bool = True) -> None:
        self._update_hud_audio()
        self._set_state("idle")
        self.telemetry.start()
        if start_audio:
            self.wake.start()
        if not self.settings.is_llm_configured():
            self.hud.add_message(
                "system",
                "CONFIGURACIÓN PENDIENTE · Abre Ajustes para conectar Gemini u OpenCode.",
            )

    def shutdown(self) -> None:
        self._shutting_down = True
        self._generation += 1
        try:
            self.player.stop()
        except Exception:
            pass
        try:
            self.telemetry.stop()
        except Exception:
            pass
        try:
            self.wake.stop()
        except Exception:
            pass

    def _wake_connect(self, engine: WakeEngine) -> None:
        engine.wake_detected.connect(self._on_wake)
        engine.question_ready.connect(self._on_question)
        engine.level_changed.connect(self._on_level)
        engine.status_changed.connect(self._on_wake_status)
        engine.model_progress.connect(self._on_model_progress)
        engine.error.connect(self._on_wake_error)

    def _update_hud_audio(self) -> None:
        in_name = self.settings.input_device_name or "Predeterminado de Windows"
        out_name = self.settings.output_device_name or "Predeterminado de Windows"
        self.hud.set_audio_info(in_name, out_name, self.settings.wake_word)

    def _output_index(self) -> int | None:
        return devices.resolve_device(
            self.settings.output_device,
            self.settings.output_device_name,
            "output",
        )

    # ------------------------------------------------------------------ State
    def _set_state(self, state: str, status: str | None = None) -> None:
        self._state = state
        self.hud.set_state(state)
        if status:
            self.hud.set_status(status)
        self.state_changed.emit(state)

    def _play_chime(self, kind: str = "wake") -> None:
        self._player_ctx = "chime"
        try:
            self.player.play_chime(kind, self._output_index())
        except Exception:
            self._player_ctx = None

    def _resume_idle(self) -> None:
        self._player_ctx = None
        self._set_state("idle")
        if not self._shutting_down:
            self.wake.resume()

    def _recover_from_error(self) -> None:
        if self._state == "error":
            self._set_state("idle")
            if not self._shutting_down:
                self.wake.resume()

    def _show_error(self, message: str, notify: bool = True) -> None:
        log.warning("%s", message)
        self.hud.add_error(message)
        self._set_state("error")
        if not self._shutting_down:
            self.wake.resume()
        QTimer.singleShot(6000, self._recover_from_error)
        if notify:
            self.notification.emit("Osiris", message)

    # ------------------------------------------------------------------- Wake
    def _on_wake(self) -> None:
        if self._state in {"thinking", "speaking"}:
            return
        if self._player_ctx == "speech":
            return
        self.hud.show_hud()
        self._set_state("listening", "Te escucho…")
        self._play_chime("wake")

    def _on_level(self, level: float) -> None:
        self.hud.set_level(level)

    def _on_wake_status(self, text: str) -> None:
        if text in {"En espera", "Detenido"}:
            if text == "En espera":
                self._wake_retry_count = 0
            self.hud.reset_status()
            return
        if self._state in {"idle", "error", "listening"}:
            self.hud.set_status(text)

    def _on_model_progress(self, percent: int, message: str) -> None:
        if self._state in {"idle", "error", "listening"}:
            suffix = f" {percent}%" if 0 < percent < 100 else ""
            self.hud.set_status(f"{message}{suffix}")

    def _on_wake_error(self, message: str) -> None:
        first = self._wake_retry_count == 0
        self._wake_retry_count += 1
        self._show_error(message, notify=first)
        if self._wake_retry_count <= 3 and not self._shutting_down:
            log.info("Reintentando el micrófono en 10 segundos (%s/3)", self._wake_retry_count)
            QTimer.singleShot(10000, self._retry_wake)

    def _retry_wake(self) -> None:
        if self._shutting_down or self._state in {"thinking", "speaking"}:
            if not self._shutting_down:
                QTimer.singleShot(5000, self._retry_wake)
            return
        if not self.wake.running:
            log.info("Reintentando abrir el micrófono…")
            try:
                self.wake.start()
            except Exception as exc:
                log.warning("No pude reintentar el micrófono: %s", exc)

    def _on_question(self, text: str, wav: bytes) -> None:
        if self._shutting_down:
            return
        try:
            self.wake.pause()
        except Exception:
            pass
        if not (text or "").strip():
            self.hud.add_message(
                "system",
                "No escuché ninguna pregunta. Di «"
                + (self.settings.wake_word or "osiris").capitalize()
                + "» y habla justo después.",
            )
            self._set_state("idle")
            self.wake.resume()
            return
        display = (text or "").strip()
        self.hud.add_message("user", display)
        self._set_state("thinking", "Consultando los sistemas…")
        image_prompt = extract_image_prompt(display)
        if image_prompt:
            self._start_image(display, image_prompt)
            return
        self._start_brain(text.strip(), wav, display)

    def listen_now(self) -> None:
        if self._shutting_down:
            return
        self._wake_retry_count = 0
        if self._state in {"thinking", "speaking"}:
            self._cancel_current()
        self.hud.show_hud()
        self.wake.resume()
        self._set_state("listening", "Te escucho…")
        self._play_chime("wake")
        self.wake.listen_now()

    def _cancel_current(self) -> None:
        self._generation += 1
        self._player_ctx = None
        self.player.stop()
        self.wake.resume()
        self._set_state("idle")

    def stop_current(self) -> None:
        if self._state in {"thinking", "speaking", "listening"} or self.player.is_playing:
            self._cancel_current()

    # ------------------------------------------------------------------ Brain
    def _system_context(self) -> str:
        return format_telemetry(self.telemetry.latest)

    def _start_brain(self, text: str, wav: bytes | None, display: str) -> None:
        self._generation += 1
        generation = self._generation
        settings_copy = self.settings.copy()
        history = list(self.history)
        audio = wav if settings_copy.llm_provider == "gemini" else None
        telemetry_context = self._system_context()
        self._pending_user_text = text or "(pregunta de voz)"

        def work():
            brain = Brain(settings_copy)
            return brain.ask(text, history, audio, telemetry_context)

        def run():
            try:
                result = work()
            except Exception as exc:
                if generation == self._generation:
                    self._brain_error.emit(generation, str(exc))
                return
            if generation == self._generation:
                self._brain_ok.emit(generation, result)

        threading.Thread(target=run, daemon=True, name="osiris-brain").start()

    def _on_brain_ok(self, generation: int, result: AskResult) -> None:
        if generation != self._generation or self._shutting_down:
            return
        reply = (result.text or "").strip()
        if not reply:
            self._on_brain_error(generation, "El cerebro no devolvió ninguna respuesta.")
            return
        self.hud.add_message("assistant", reply)
        user_text = self._pending_user_text or "(pregunta de voz)"
        self.history.append({"role": "user", "text": user_text})
        self.history.append({"role": "assistant", "text": reply})
        max_messages = self.settings.max_history * 2
        self.history = self.history[-max_messages:]

        if self.settings.mute_tts:
            self._set_state("idle")
            self._play_chime("done")
            self.wake.resume()
            return
        self._set_state("speaking", "Generando voz…")
        self._start_tts(reply, generation)

    def _start_tts(self, text: str, generation: int) -> None:
        settings_copy = self.settings.copy()

        def work():
            return TTSService(settings_copy).synthesize(text)

        def run():
            try:
                result = work()
            except Exception as exc:
                if generation == self._generation:
                    self._tts_error.emit(generation, str(exc))
                return
            if generation == self._generation:
                self._tts_ok.emit(generation, result)

        threading.Thread(target=run, daemon=True, name="osiris-tts").start()

    def _on_brain_error(self, generation: int, message: str) -> None:
        if generation != self._generation:
            return
        clean = str(message)
        if "API key" in clean or "OpenCode" in clean or "Gemini" in clean:
            self.needs_settings.emit(2, clean)
        self._show_error(clean)
        self._play_chime("error")

    def _on_tts_ok(self, generation: int, result) -> None:
        if generation != self._generation or self._shutting_down:
            return
        if getattr(result, "warning", None):
            self.hud.add_message("system", result.warning)
        self._player_ctx = "speech"
        try:
            self.player.play(result.clip, self._output_index())
        except Exception as exc:
            self._on_tts_error(generation, f"No pude reproducir la voz: {exc}")

    def _on_tts_error(self, generation: int, message: str) -> None:
        if generation != self._generation:
            return
        self._show_error(f"No pude generar la voz: {message}")
        self._play_chime("error")

    # ----------------------------------------------------------------- Imagen
    def _start_image(self, text: str, prompt: str) -> None:
        self._generation += 1
        generation = self._generation
        self._pending_user_text = text or "(imagen)"
        self._set_state("thinking", "Generando imagen…")

        def run():
            try:
                path = generate_image_pollinations(prompt)
            except Exception as exc:
                if generation == self._generation:
                    self._image_error.emit(generation, str(exc))
                return
            if generation == self._generation:
                self._image_ok.emit(generation, str(path))

        threading.Thread(target=run, daemon=True, name="osiris-image").start()

    def _on_image_ok(self, generation: int, path: str) -> None:
        if generation != self._generation or self._shutting_down:
            return
        reply = f"Imagen generada y abierta: {path}"
        self.hud.add_message("assistant", reply)
        user_text = self._pending_user_text or "(imagen)"
        self.history.append({"role": "user", "text": user_text})
        self.history.append({"role": "assistant", "text": reply})
        max_messages = self.settings.max_history * 2
        self.history = self.history[-max_messages:]
        spoken = "Listo. Generé la imagen y la abrí en tu visor."
        if self.settings.mute_tts:
            self._set_state("idle")
            self._play_chime("done")
            self.wake.resume()
            return
        self._set_state("speaking", "Mostrando imagen…")
        self._start_tts(spoken, generation)

    def _on_image_error(self, generation: int, message: str) -> None:
        if generation != self._generation:
            return
        self._show_error(f"No pude generar la imagen: {message}")

    def _on_player_finished(self) -> None:
        if self._player_ctx == "speech":
            self._player_ctx = None
            self._set_state("idle")
            if not self._shutting_down:
                self.wake.resume()
        elif self._player_ctx == "chime":
            self._player_ctx = None

    def _on_player_failed(self, message: str) -> None:
        if self._player_ctx == "speech":
            self._show_error(message)
            self._play_chime("error")
        self._player_ctx = None

    # ------------------------------------------------------------------ Text
    def ask_text(self, text: str) -> None:
        text = (text or "").strip()
        if not text or self._shutting_down:
            return
        if self._state in {"thinking", "speaking", "listening"}:
            self._cancel_current()
        try:
            self.wake.pause()
        except Exception:
            pass
        self.hud.show_hud()
        self.hud.add_message("user", text)
        self._set_state("thinking", "Consultando los sistemas…")
        image_prompt = extract_image_prompt(text)
        if image_prompt:
            self._start_image(text, image_prompt)
            return
        self._start_brain(text, None, text)

    # ---------------------------------------------------------------- Settings
    def apply_settings(self, new_settings: Settings) -> None:
        old = self.settings
        new_settings.validate()
        save_settings(new_settings)
        self.settings = new_settings
        self.tts.update_settings(new_settings)
        self.brain.update_settings(new_settings)
        self.hud.update_settings(new_settings)
        self._update_hud_audio()

        try:
            from . import autostart

            autostart.set_enabled(new_settings.start_with_windows)
        except Exception as exc:
            log.warning("No pude actualizar el inicio con Windows: %s", exc)

        wake_changed = any(
            (
                old.input_device != new_settings.input_device,
                old.input_device_name != new_settings.input_device_name,
                old.stt_model != new_settings.stt_model,
                old.wake_word != new_settings.wake_word,
                old.end_silence_ms != new_settings.end_silence_ms,
            )
        )
        if wake_changed:
            self.wake.stop()
            self.wake = WakeEngine(new_settings, self)
            self._wake_connect(self.wake)
            if not self._shutting_down:
                self.wake.start()
                if self._state in {"thinking", "speaking"}:
                    self.wake.pause()
        if new_settings.mute_tts and old.mute_tts is False:
            if self._state == "speaking":
                self._cancel_current()

        self.settings_changed.emit(new_settings)
        self._set_state("idle" if self._state not in {"listening", "thinking", "speaking"} else self._state)
        log.info("Ajustes guardados.")

    # -------------------------------------------------------------- Telemetry
    def _on_telemetry(self, snapshot: TelemetrySnapshot) -> None:
        self.latest_telemetry = snapshot
        self.hud.set_telemetry(snapshot)

    # ------------------------------------------------------------- Conversation
    def clear_conversation(self) -> None:
        self.history.clear()
        self.hud.clear_chat()
        self._set_state("idle" if self._state not in {"listening", "thinking", "speaking"} else self._state)
