from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from osiris.config import Settings
from osiris.telemetry import FanInfo, TelemetrySnapshot
from osiris.ui.hud import HudWindow


@pytest.fixture(scope="session")
def app():
    instance = QApplication.instance() or QApplication([])
    yield instance


def test_hud_renders(app):
    settings = Settings(onboarded=True, gemini_api_key="demo")
    hud = HudWindow(settings)
    hud.set_state("listening")
    hud.set_level(0.4)
    hud.set_telemetry(
        TelemetrySnapshot(
            cpu_percent=20,
            cpu_temp=55,
            cpu_freq_ghz=3.8,
            cpu_name="CPU de prueba",
            ram_percent=50,
            ram_used_gb=8,
            ram_total_gb=16,
            gpu_name="GPU de prueba",
            gpu_percent=30,
            gpu_temp=60,
            gpu_power=100,
            gpu_fan_rpm=1800,
            gpu_fan_percent=55,
            vram_used_gb=4,
            vram_total_gb=8,
            fans=[FanInfo("GPU", 1800, 55)],
            source="TEST",
        )
    )
    hud.add_message("user", "Hola Osiris")
    hud.add_message("assistant", "Hola. Todos los sistemas están en línea.")
    hud.show()
    app.processEvents()
    pixmap = hud.grab()
    assert not pixmap.isNull()
    hud.prepare_quit()
    hud.close()
