from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any

from .paths import settings_path

# Modelo público de Fish Audio: "Kasane Teto (español)".
# Es un modelo de la comunidad; consulta el README antes de usarlo.
DEFAULT_FISH_MODEL = "0118a35dcb604837abe7961a43e13ba8"
DEFAULT_EDGE_VOICE = "es-MX-DaliaNeural"
DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
CONFIG_REVISION = 2


@dataclass
class Settings:
    assistant_name: str = "Osiris"
    user_name: str = ""
    wake_word: str = "osiris"

    # Audio
    input_device: int | None = None
    input_device_name: str = ""
    output_device: int | None = None
    output_device_name: str = ""
    show_all_audio_apis: bool = False
    stt_model: str = "small"  # small | full
    end_silence_ms: int = 2600

    # Voz
    tts_engine: str = "auto"  # auto | fish | edge | sapi
    edge_voice: str = DEFAULT_EDGE_VOICE
    edge_rate: str = "+8%"
    edge_pitch: str = "+18Hz"
    sapi_voice: str = ""
    sapi_rate: int = 2
    fish_api_key: str = ""
    fish_model: str = DEFAULT_FISH_MODEL
    fish_tts_model: str = "s3-pro-free"
    fish_latency: str = "balanced"

    # Cerebro
    llm_provider: str = "gemini"  # gemini | opencode
    gemini_api_key: str = ""
    gemini_model: str = DEFAULT_GEMINI_MODEL
    opencode_command: str = "opencode"
    opencode_model: str = ""
    custom_instructions: str = ""
    max_history: int = 6

    # Comportamiento
    mute_tts: bool = False
    auto_update: bool = True
    start_minimized: bool = True
    start_with_windows: bool = True
    always_on_top: bool = True
    onboarded: bool = False
    config_revision: int = CONFIG_REVISION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Settings":
        allowed = {f.name for f in fields(cls)}
        clean = {k: v for k, v in data.items() if k in allowed}
        return cls(**clean)

    def copy(self) -> "Settings":
        return Settings.from_dict(self.to_dict())

    def validate(self) -> None:
        if self.tts_engine not in {"auto", "fish", "edge", "sapi"}:
            self.tts_engine = "auto"
        if self.llm_provider not in {"gemini", "opencode"}:
            self.llm_provider = "gemini"
        if self.stt_model not in {"small", "full"}:
            self.stt_model = "small"
        self.end_silence_ms = max(1200, min(6000, int(self.end_silence_ms or 2600)))
        if self.fish_latency not in {"low", "balanced", "normal"}:
            self.fish_latency = "balanced"
        if self.fish_tts_model not in {"s3-pro-free", "s3-pro"}:
            self.fish_tts_model = "s3-pro-free"
        self.max_history = max(1, min(20, int(self.max_history or 6)))
        self.config_revision = CONFIG_REVISION
        self.sapi_rate = max(-10, min(10, int(self.sapi_rate or 0)))
        self.wake_word = (self.wake_word or "osiris").strip().lower()

    def is_llm_configured(self) -> bool:
        if self.llm_provider == "gemini":
            return bool(self.gemini_api_key.strip())
        return bool(self.opencode_command.strip())

    def effective_tts_engine(self) -> str:
        if self.tts_engine == "auto":
            return "fish" if self.fish_api_key.strip() else "edge"
        return self.tts_engine


def load_settings(path: Path | None = None) -> Settings:
    target = path or settings_path()
    if not target.exists():
        return Settings()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        settings = Settings.from_dict(data)
        raw_revision = 0
        try:
            raw_revision = int(data.get("config_revision", 0))
        except (TypeError, ValueError):
            raw_revision = 0
        if raw_revision < CONFIG_REVISION:
            # Migración 1.0.x -> 1.0.1: inicio con Windows y HUD solo al despertar.
            settings.start_with_windows = True
            settings.start_minimized = True
            settings.config_revision = CONFIG_REVISION
            settings.validate()
            try:
                save_settings(settings, target)
            except Exception:
                pass
        settings.validate()
        return settings
    except Exception:
        # Una configuración corrupta no debe impedir que arranque la app.
        try:
            bad = target.with_suffix(".bad.json")
            target.replace(bad)
        except Exception:
            pass
        return Settings()


def save_settings(settings: Settings, path: Path | None = None) -> None:
    target = path or settings_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    settings.validate()
    payload = json.dumps(settings.to_dict(), ensure_ascii=False, indent=2)
    fd, tmp_name = tempfile.mkstemp(prefix="osiris-", suffix=".json", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, target)
    finally:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
