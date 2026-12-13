from __future__ import annotations

import json
from pathlib import Path

import pytest

from osiris.config import Settings, load_settings, save_settings
from osiris.textutils import (
    chunk_text,
    clean_for_speech,
    contains_wake,
    extract_image_prompt,
    normalize_text,
    strip_wake,
)
from osiris.updater import is_newer, parse_version


def test_normalize_text():
    assert normalize_text("Osíris, ¿qué hora es?") == "osiris que hora es"


@pytest.mark.parametrize(
    "phrase",
    [
        "osiris",
        "Osiris, ¿qué hora es?",
        "oye osiris",
        "o siris",
        "hey osiris",
        "ÓSIRIS",
    ],
)
def test_contains_wake_positive(phrase):
    assert contains_wake(phrase)


@pytest.mark.parametrize("phrase", ["los iris", "iris", "hola", "orion"])
def test_contains_wake_negative(phrase):
    assert not contains_wake(phrase)


def test_strip_wake():
    result = strip_wake("Osiris, ¿qué hora es?")
    assert "qué" in result.lower() and "hora" in result.lower()
    assert strip_wake("oye Osiris dime un chiste").lower() == "dime un chiste"
    assert strip_wake("Osiris") == ""


def test_extract_image_prompt():
    assert extract_image_prompt("Osiris, genera una imagen de un gato astronauta") == "un gato astronauta"
    assert extract_image_prompt("hazme un dibujo de un coche rojo") == "un coche rojo"
    assert extract_image_prompt("¿Puedes generar una imagen de una ciudad futurista?") == "una ciudad futurista"
    assert extract_image_prompt("crea un logo para mi canal") == "un logo para mi canal"
    assert extract_image_prompt("busca una imagen de gatos") is None


def test_chunk_text_respects_limit():
    text = "Hola. " * 120
    chunks = chunk_text(text, max_len=80)
    assert chunks
    assert all(len(chunk) <= 100 for chunk in chunks)


def test_clean_for_speech():
    assert "**" not in clean_for_speech("**Hola** [link](https://example.com)")
    assert "https" not in clean_for_speech("Mira https://example.com ahora")


def test_config_roundtrip(tmp_path: Path):
    path = tmp_path / "settings.json"
    settings = Settings(
        assistant_name="Osiris",
        wake_word="osiris",
        tts_engine="edge",
        edge_voice="es-MX-DaliaNeural",
        gemini_api_key="secreto",
        onboarded=True,
    )
    save_settings(settings, path)
    loaded = load_settings(path)
    assert loaded.assistant_name == "Osiris"
    assert loaded.edge_voice == "es-MX-DaliaNeural"
    assert loaded.onboarded is True
    assert loaded.start_with_windows is True
    assert loaded.start_minimized is True
    assert loaded.config_revision == 2
    assert json.loads(path.read_text(encoding="utf-8"))["gemini_api_key"] == "secreto"


def test_config_migration_enables_hidden_start(tmp_path: Path):
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps(
            {
                "assistant_name": "Osiris",
                "onboarded": True,
                "start_with_windows": False,
                "start_minimized": False,
            }
        ),
        encoding="utf-8",
    )
    loaded = load_settings(path)
    assert loaded.start_with_windows is True
    assert loaded.start_minimized is True
    assert loaded.config_revision == 2
    migrated = json.loads(path.read_text(encoding="utf-8"))
    assert migrated["config_revision"] == 2


def test_version_compare():
    assert parse_version("v1.2.3") == (1, 2, 3)
    assert is_newer("1.0.1", "1.0.0")
    assert not is_newer("1.0.0", "1.0.0")
    assert not is_newer("0.9.9", "1.0.0")
