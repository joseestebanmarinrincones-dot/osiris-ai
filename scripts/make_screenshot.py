"""Genera la captura de pantalla de la documentación (Windows, sin consola)."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from osiris.config import Settings
from osiris.telemetry import TelemetryMonitor
from osiris.ui import theme
from osiris.ui.hud import HudWindow


def main() -> None:
    app = QApplication([])
    theme.apply_base_theme(app)
    settings = Settings(onboarded=True, gemini_api_key="demo")
    hud = HudWindow(settings)
    hud.set_audio_info("Predeterminado de Windows", "Predeterminado de Windows", "osiris")
    hud.chat.clear_chat()
    hud.add_message("user", "Osiris, ¿cómo está mi PC?")
    hud.add_message(
        "assistant",
        "Sistemas estables. La GPU está a 43 °C con el ventilador a 2 633 RPM, "
        "la CPU ronda el 25 % y la RAM está al 50 %. No detecto anomalías en el reactor.",
    )
    hud.set_state("listening")
    hud.set_level(0.35)
    monitor = TelemetryMonitor(1.0)
    monitor.updated.connect(hud.set_telemetry)
    monitor.start()
    hud.show()

    def capture() -> None:
        hud.grab().save("assets/screenshot.png")
        monitor.stop()
        hud.prepare_quit()
        hud.close()
        app.quit()

    QTimer.singleShot(11000, capture)
    app.exec()


if __name__ == "__main__":
    main()
