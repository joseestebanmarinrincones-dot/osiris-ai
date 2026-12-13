from __future__ import annotations

import argparse
import getpass
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QTimer, Qt, QUrl
from PySide6.QtGui import QAction, QDesktopServices
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from . import autostart, updater
from .audio import devices
from .config import Settings, load_settings, save_settings
from .controller import AssistantController
from .logging_setup import setup_logging
from .paths import is_frozen, executable_path
from .ui import theme
from .ui.async_utils import run_task
from .ui.hud import HudWindow
from .ui.settings_dialog import SettingsDialog
from .version import APP_NAME, VERSION

log = setup_logging()

SERVER_NAME = f"OsirisAssistant-{getpass.getuser()}"

_STATE_TEXT = {
    "idle": "en espera",
    "listening": "escuchando",
    "thinking": "procesando",
    "speaking": "hablando",
    "error": "alerta",
}


class OsirisApp:
    def __init__(self, argv: list[str], smoke_test: bool = False, background: bool = False) -> None:
        self.argv = argv
        self.smoke_test = smoke_test
        self.background = background
        self._tasks: list = []
        self._settings_dialog: SettingsDialog | None = None
        self._pending_update = None
        self._hidden_notice_shown = False
        self._server: QLocalServer | None = None
        self._auto_update_timer = QTimer()
        self._auto_update_timer.setInterval(6 * 60 * 60 * 1000)
        self._auto_update_timer.timeout.connect(lambda: self.check_updates(manual=False))

        self.qt = QApplication(argv)
        self.qt.setApplicationName(APP_NAME)
        self.qt.setApplicationDisplayName(APP_NAME)
        self.qt.setOrganizationName("Osiris")
        self.qt.setQuitOnLastWindowClosed(False)
        theme.apply_base_theme(self.qt)

        self.settings: Settings = load_settings()
        self.settings.validate()
        self.hud = HudWindow(self.settings)
        self.controller = AssistantController(self.settings, self.hud, self.qt)

        self._build_tray()
        self._connect()
        self._single_instance_ok = self._init_single_instance()
        if not self._single_instance_ok and not smoke_test:
            QTimer.singleShot(200, self.qt.quit)
            return

        self.controller.start(start_audio=not smoke_test)

        if not smoke_test:
            self._maybe_onboard()
            autostart.set_enabled(self.settings.start_with_windows)
            if self.settings.auto_update:
                QTimer.singleShot(12000, lambda: self.check_updates(manual=False))
                self._auto_update_timer.start()
            if not self.background and not self.settings.start_minimized:
                self.hud.show_hud()
            else:
                self.hud.hide()
                self.tray.showMessage(
                    "Osiris en línea",
                    f"Estoy en segundo plano. Di «{self.settings.wake_word}» para activarme.",
                    QSystemTrayIcon.MessageIcon.Information,
                    3500,
                )
        else:
            log.info("Smoke test: interfaz creada.")
            self.hud.show()
            ok = self._run_smoke_self_test()
            QTimer.singleShot(1800, lambda: self.qt.exit(0 if ok else 1))

    def _run_smoke_self_test(self) -> bool:
        """Comprueba que el .exe empaquetado incluye audio, Vosk, Edge y pywin32."""
        results: dict[str, object] = {}
        ok = True
        try:
            import miniaudio  # noqa: F401

            import io
            import wave

            import numpy as np

            from .audio.player import clip_from_bytes

            buffer = io.BytesIO()
            with wave.open(buffer, "wb") as handle:
                handle.setnchannels(1)
                handle.setsampwidth(2)
                handle.setframerate(16000)
                handle.writeframes(b"\x00\x00" * 3200)
            clip = clip_from_bytes(buffer.getvalue(), samplerate=16000)
            results["miniaudio"] = f"ok ({clip.duration:.2f}s)"
            if len(clip.samples) == 0:
                ok = False
        except Exception as exc:
            results["miniaudio"] = f"ERROR: {exc}"
            ok = False
        try:
            import vosk  # noqa: F401

            results["vosk"] = "ok"
        except Exception as exc:
            results["vosk"] = f"ERROR: {exc}"
            ok = False
        try:
            import edge_tts  # noqa: F401

            results["edge_tts"] = "ok"
        except Exception as exc:
            results["edge_tts"] = f"ERROR: {exc}"
            ok = False
        try:
            import pythoncom
            import win32com.client  # noqa: F401

            results["win32com"] = "ok"
        except Exception as exc:
            results["win32com"] = f"ERROR: {exc}"
            ok = False
        try:
            from .audio.tts import TTSService

            sapi_settings = self.settings.copy()
            sapi_settings.tts_engine = "sapi"
            sapi_settings.sapi_voice = ""
            sapi = TTSService(sapi_settings).synthesize("Prueba de audio de Osiris.")
            results["sapi"] = f"ok ({sapi.clip.duration:.2f}s)"
        except Exception as exc:
            results["sapi"] = f"aviso: {exc}"
        try:
            from .audio import devices

            inputs = devices.list_devices("input")
            outputs = devices.list_devices("output")
            results["devices"] = f"{len(inputs)} entradas, {len(outputs)} salidas"
        except Exception as exc:
            results["devices"] = f"aviso: {exc}"
        log.info("Smoke test: %s", results)
        try:
            from .paths import data_dir

            (data_dir() / "smoke.json").write_text(
                __import__("json").dumps(results, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass
        return ok


    # ------------------------------------------------------------------ Tray
    def _build_tray(self) -> None:
        self.tray = QSystemTrayIcon(theme.app_icon(), self.qt)
        self.tray.setToolTip("Osiris · en espera")
        menu = QMenu()
        self.show_action = QAction("Mostrar a Osiris", menu)
        self.show_action.triggered.connect(self.show_hud)
        menu.addAction(self.show_action)
        self.listen_action = QAction("Escuchar ahora", menu)
        self.listen_action.triggered.connect(self.controller.listen_now)
        menu.addAction(self.listen_action)
        self.stop_action = QAction("Detener", menu)
        self.stop_action.triggered.connect(self._stop_current)
        menu.addAction(self.stop_action)
        menu.addSeparator()
        self.mute_action = QAction("Silenciar voz", menu)
        self.mute_action.setCheckable(True)
        self.mute_action.setChecked(self.settings.mute_tts)
        self.mute_action.toggled.connect(self._toggle_mute)
        menu.addAction(self.mute_action)
        self.settings_action = QAction("Ajustes…", menu)
        self.settings_action.triggered.connect(lambda: self.open_settings(0))
        menu.addAction(self.settings_action)
        self.update_action = QAction("Buscar actualizaciones", menu)
        self.update_action.triggered.connect(lambda: self.check_updates(manual=True))
        menu.addAction(self.update_action)
        menu.addSeparator()
        quit_action = QAction("Salir de Osiris", menu)
        quit_action.triggered.connect(self.quit_app)
        menu.addAction(quit_action)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            if self.hud.isVisible():
                self.hud.raise_()
            else:
                self.hud.show_hud()

    def _connect(self) -> None:
        self.hud.settings_requested.connect(lambda: self.open_settings(0))
        self.hud.hidden_to_tray.connect(self._on_hidden)
        self.controller.state_changed.connect(self._on_state)
        self.controller.notification.connect(self._notify)
        self.controller.needs_settings.connect(self._on_needs_settings)
        self.controller.settings_changed.connect(self._on_settings_changed)

    def _on_state(self, state: str) -> None:
        self.tray.setToolTip(f"Osiris · {_STATE_TEXT.get(state, state)}")

    def _on_settings_changed(self, settings: Settings) -> None:
        self.settings = settings
        self.mute_action.blockSignals(True)
        self.mute_action.setChecked(settings.mute_tts)
        self.mute_action.blockSignals(False)
        if settings.auto_update and not self._auto_update_timer.isActive():
            self._auto_update_timer.start()
        elif not settings.auto_update and self._auto_update_timer.isActive():
            self._auto_update_timer.stop()
        self.tray.setToolTip(f"Osiris · {_STATE_TEXT.get(self.controller._state, 'en espera')}")

    def _on_hidden(self) -> None:
        if not self._hidden_notice_shown:
            self._hidden_notice_shown = True
            self.tray.showMessage(
                "Osiris sigue activo",
                f"Estoy en la bandeja del sistema. Di «{self.settings.wake_word}» o haz clic en el icono.",
                QSystemTrayIcon.MessageIcon.Information,
                3000,
            )

    def _notify(self, title: str, message: str) -> None:
        self.tray.showMessage(title, message, QSystemTrayIcon.MessageIcon.Warning, 4500)

    def _toggle_mute(self, muted: bool) -> None:
        new_settings = self.settings.copy()
        new_settings.mute_tts = muted
        try:
            self.controller.apply_settings(new_settings)
        except Exception as exc:
            self._notify("Osiris", f"No pude guardar el silencio: {exc}")

    def _stop_current(self) -> None:
        self.controller.stop_current()

    # ------------------------------------------------------------------ Show
    def show_hud(self) -> None:
        self.hud.show_hud()

    def _signal_to_show(self) -> None:
        if self.smoke_test:
            return
        self.show_hud()

    # --------------------------------------------------------------- Settings
    def open_settings(self, initial_tab: int = 0) -> None:
        if self.smoke_test:
            return
        if not self.hud.isVisible():
            self.show_hud()
        if self._settings_dialog is not None:
            self._settings_dialog.raise_()
            self._settings_dialog.activateWindow()
            return
        dialog = SettingsDialog(self.controller, initial_tab=initial_tab, parent=self.hud)
        dialog.updates_requested.connect(lambda: self.check_updates(manual=True))
        dialog.finished.connect(self._settings_closed)
        self._settings_dialog = dialog
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def _dialog_parent(self):
        if self._settings_dialog is not None:
            return self._settings_dialog
        return self.hud

    def _settings_closed(self, result: int) -> None:
        self._settings_dialog = None
        if self.controller.settings.is_llm_configured():
            self.hud.set_status("Sistemas listos.")
        else:
            self.hud.set_status("Falta conectar el cerebro en Ajustes.")

    def _on_needs_settings(self, tab: int, message: str) -> None:
        if self._settings_dialog is None and not self.settings.onboarded:
            QTimer.singleShot(400, lambda: self.open_settings(tab))
        else:
            self.tray.showMessage(
                "Osiris necesita configuración",
                "Abre Ajustes para revisar el cerebro o las claves.",
                QSystemTrayIcon.MessageIcon.Information,
                3500,
            )

    def _maybe_onboard(self) -> None:
        if self.smoke_test:
            return
        if not self.settings.onboarded:
            self.hud.add_message(
                "system",
                "PRIMER ARRANQUE · Conecta tu cerebro (Gemini u OpenCode) y elige tu voz. "
                "La voz Teto aproximada funciona sin claves; para la Teto real añade Fish Audio.",
            )
            self.show_hud()
            QTimer.singleShot(900, lambda: self.open_settings(2))
        elif not self.settings.is_llm_configured():
            self.hud.add_message(
                "system",
                "SIN CEREBRO CONFIGURADO · Abre Ajustes → Cerebro para conectar Gemini u OpenCode.",
            )

    # --------------------------------------------------------------- Updates
    def check_updates(self, manual: bool = False) -> None:
        if manual and not self.smoke_test:
            self.tray.showMessage(
                "Osiris",
                "Buscando actualizaciones…",
                QSystemTrayIcon.MessageIcon.Information,
                1800,
            )
        run_task(
            self.qt,
            updater.check_for_updates,
            lambda info: self._on_update_found(info, manual),
            lambda error: self._on_update_error(error, manual),
            self._tasks,
        )

    def _on_update_found(self, info, manual: bool) -> None:
        if info is None:
            if manual:
                QMessageBox.information(
                    self._dialog_parent(),
                    "Sin actualizaciones",
                    f"Osiris {VERSION} es la versión más reciente.",
                )
            return
        if self._pending_update and self._pending_update[1].version == info.version:
            return
        log.info("Actualización disponible: %s", info.version)
        self.hud.add_message(
            "system",
            f"ACTUALIZACIÓN DISPONIBLE · Osiris {info.version}.",
        )
        if not info.can_auto_install or not is_frozen():
            if manual:
                answer = QMessageBox.question(
                    self._dialog_parent(),
                    "Actualización disponible",
                    f"Hay una nueva versión: {info.version}.\n\n"
                    "Esta instalación se ejecuta desde el código fuente, así que debes "
                    "actualizarla manualmente. ¿Quieres abrir la página de descargas?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.Yes,
                )
                if answer == QMessageBox.StandardButton.Yes:
                    QDesktopServices.openUrl(QUrl(info.html_url))
            else:
                self.tray.showMessage(
                    "Actualización de Osiris",
                    f"Hay una versión nueva ({info.version}). Abre Ajustes → General para verla.",
                    QSystemTrayIcon.MessageIcon.Information,
                    4000,
                )
            return
        if manual:
            answer = QMessageBox.question(
                self._dialog_parent(),
                "Actualización disponible",
                f"Osiris {info.version} está disponible.\n\n¿Quieres descargarla ahora? "
                "La instalación se completará al reiniciar.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.tray.showMessage(
            "Actualización de Osiris",
            f"Descargando Osiris {info.version} en segundo plano…",
            QSystemTrayIcon.MessageIcon.Information,
            3000,
        )

        def download():
            return updater.download_update(info)

        def done(path):
            self._pending_update = (path, info)
            self.hud.add_message("system", f"ACTUALIZACIÓN LISTA · Osiris {info.version}.")
            answer = QMessageBox.question(
                self._dialog_parent(),
                "Actualización lista",
                f"Osiris {info.version} ya está descargado.\n\n¿Quieres reiniciar y actualizar ahora?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer == QMessageBox.StandardButton.Yes:
                self._install_pending_update()

        def error(message: str):
            log.warning("No pude descargar la actualización: %s", message)
            self.tray.showMessage(
                "Actualización de Osiris",
                f"No pude descargar la actualización: {message}",
                QSystemTrayIcon.MessageIcon.Warning,
                4500,
            )

        run_task(self.qt, download, done, error, self._tasks)

    def _on_update_error(self, error: str, manual: bool) -> None:
        log.info("Comprobación de actualizaciones fallida: %s", error)
        if manual:
            QMessageBox.warning(
                self._dialog_parent(),
                "Actualizaciones",
                f"No pude comprobar las actualizaciones:\n{error}",
            )

    def _install_pending_update(self) -> None:
        if not self._pending_update:
            return
        path, info = self._pending_update
        try:
            self.hud.prepare_quit()
            updater.apply_update(path, executable_path(), args="--background")
        except Exception as exc:
            QMessageBox.warning(
                self._dialog_parent(),
                "Actualización",
                f"No pude aplicar la actualización:\n{exc}",
            )
            return
        self.controller.shutdown()
        self.tray.hide()
        self.qt.quit()

    # ------------------------------------------------------------- Instancia
    def _init_single_instance(self) -> bool:
        if self.smoke_test:
            return True
        probe = QLocalSocket()
        probe.connectToServer(SERVER_NAME)
        if probe.waitForConnected(250):
            probe.write(b"show")
            probe.flush()
            probe.waitForBytesWritten(250)
            probe.disconnectFromServer()
            return False
        QLocalServer.removeServer(SERVER_NAME)
        self._server = QLocalServer(self.qt)
        self._server.newConnection.connect(self._on_new_connection)
        if not self._server.listen(SERVER_NAME):
            log.warning("No pude crear la instancia única: %s", self._server.errorString())
            return True
        return True

    def _on_new_connection(self) -> None:
        if not self._server:
            return
        socket = self._server.nextPendingConnection()
        if socket is None:
            return
        socket.readyRead.connect(lambda: socket.readAll())
        socket.disconnected.connect(socket.deleteLater)
        QTimer.singleShot(50, self._signal_to_show)

    # ------------------------------------------------------------------ Quit
    def quit_app(self) -> None:
        self.controller.shutdown()
        self.hud.prepare_quit()
        if self._server:
            self._server.close()
        self.tray.hide()
        self.qt.quit()

    def run(self) -> int:
        self.qt.aboutToQuit.connect(self.controller.shutdown)
        if self._settings_dialog is not None:
            self._settings_dialog.raise_()
        return self.qt.exec()


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="Osiris", add_help=True)
    parser.add_argument("--background", action="store_true", help="Arrancar oculto en la bandeja")
    parser.add_argument("--smoke-test", action="store_true", help="Iniciar la interfaz y salir")
    parser.add_argument("--debug", action="store_true", help="Registro detallado")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    args = _parse_args(argv[1:])
    if args.debug:
        import logging

        logging.getLogger("osiris").setLevel(logging.DEBUG)
    setup_logging(debug=args.debug)

    def hook(exc_type, exc, tb):
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        log.error("Excepción no controlada:\n%s", text)
        try:
            QMessageBox.critical(None, "Osiris", f"Ocurrió un error inesperado:\n{exc}")
        except Exception:
            pass

    sys.excepthook = hook
    app = OsirisApp(argv, smoke_test=args.smoke_test, background=args.background)
    return app.run()


if __name__ == "__main__":
    raise SystemExit(main())
