from __future__ import annotations

import asyncio
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

import requests

from ..config import Settings
from ..logging_setup import setup_logging
from ..paths import cache_dir
from .player import AudioClip, clip_from_bytes, concat_clips

log = setup_logging()

FISH_TTS_URL = "https://api.fish.audio/v1/tts"
EDGE_PREVIEW_TEXT = "Hola, soy Osiris. Esta es mi voz. ¿En qué puedo ayudarte?"

# Voces de Edge que suenan bien en español. El usuario también puede cargar
# la lista completa desde Ajustes.
CURATED_EDGE_VOICES: dict[str, str] = {
    "es-MX-DaliaNeural": "Dalia · México (femenina, cálida)",
    "es-MX-JorgeNeural": "Jorge · México (masculina)",
    "es-ES-ElviraNeural": "Elvira · España (femenina)",
    "es-ES-XimenaNeural": "Ximena · España (femenina)",
    "es-ES-AlvaroNeural": "Álvaro · España (masculina)",
    "es-US-PalomaNeural": "Paloma · Estados Unidos (femenina)",
    "es-US-AlonsoNeural": "Alonso · Estados Unidos (masculino)",
    "es-AR-ElenaNeural": "Elena · Argentina (femenina)",
    "es-CO-SalomeNeural": "Salomé · Colombia (femenina)",
    "es-PE-CamilaNeural": "Camila · Perú (femenina)",
    "es-VE-PaolaNeural": "Paola · Venezuela (femenina)",
    "es-CL-CatalinaNeural": "Catalina · Chile (femenina)",
    "en-US-AriaNeural": "Aria · inglés (femenina)",
    "ja-JP-NanamiNeural": "Nanami · japonés (femenina)",
}


class TTSError(RuntimeError):
    pass


@dataclass
class SynthResult:
    clip: AudioClip
    engine: str
    warning: str | None = None


def _co_init():
    try:
        import pythoncom

        pythoncom.CoInitialize()
        return pythoncom
    except Exception:
        return None


def list_sapi_voices() -> list[str]:
    """Lista las voces instaladas en Windows (SAPI5)."""
    if os.name != "nt":
        return []
    com = _co_init()
    try:
        import win32com.client

        voice = win32com.client.Dispatch("SAPI.SpVoice")
        return [str(token.GetDescription()) for token in voice.GetVoices()]
    except Exception as exc:
        log.warning("No se pudieron listar voces SAPI: %s", exc)
        return []
    finally:
        if com:
            try:
                com.CoUninitialize()
            except Exception:
                pass


def fetch_edge_voices() -> list[dict[str, str]]:
    """Descarga el catálogo completo de voces de Edge (necesita internet)."""
    import edge_tts

    async def _fetch():
        return await edge_tts.list_voices()

    voices = asyncio.run(_fetch())
    result: list[dict[str, str]] = []
    for voice in voices:
        short = str(voice.get("ShortName", ""))
        if not short:
            continue
        locale = str(voice.get("Locale", ""))
        gender = str(voice.get("Gender", ""))
        result.append(
            {
                "short": short,
                "locale": locale,
                "gender": gender,
                "label": f"{short} · {locale} · {gender}",
            }
        )
    result.sort(key=lambda item: (item["locale"], item["short"]))
    return result


class TTSService:
    """Sintetiza texto usando Fish Audio, Edge TTS o las voces de Windows."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def update_settings(self, settings: Settings) -> None:
        self.settings = settings

    def synthesize(self, text: str) -> SynthResult:
        text = (text or "").strip()
        if not text:
            raise TTSError("El texto para hablar está vacío.")
        requested = self.settings.effective_tts_engine()
        if requested == "fish":
            order = ["fish", "edge", "sapi"]
        elif requested == "edge":
            order = ["edge", "sapi"]
        elif requested == "sapi":
            order = ["sapi"]
        else:
            order = ["edge", "sapi"]

        errors: list[str] = []
        for i, engine in enumerate(order):
            try:
                clip = self._synthesize_with(engine, text)
                warning = None
                if i > 0:
                    label = {"fish": "Fish Audio", "edge": "Edge TTS", "sapi": "voz de Windows"}[engine]
                    warning = f"Usé {label} porque la voz principal no estaba disponible."
                return SynthResult(clip=clip, engine=engine, warning=warning)
            except Exception as exc:
                log.warning("TTS %s falló: %s", engine, exc)
                errors.append(f"{engine}: {exc}")
        raise TTSError("No pude generar la voz. " + " | ".join(errors))

    def _synthesize_with(self, engine: str, text: str) -> AudioClip:
        if engine == "fish":
            return self._fish(text)
        if engine == "edge":
            return self._edge(text)
        if engine == "sapi":
            return self._sapi(text)
        raise TTSError(f"Motor de voz desconocido: {engine}")

    # ----------------------------- Fish Audio -----------------------------
    def _fish(self, text: str) -> AudioClip:
        key = self.settings.fish_api_key.strip()
        if not key:
            raise TTSError("Falta la API key de Fish Audio.")
        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "model": self.settings.fish_tts_model or "s3-pro-free",
        }
        payload = {
            "text": text,
            "reference_id": self.settings.fish_model.strip(),
            "format": "mp3",
            "mp3_bitrate": 128,
            "chunk_length": 200,
            "normalize": True,
            "language": "es",
            "latency": self.settings.fish_latency,
            "prosody": {"speed": 1.04, "volume": 0, "normalize_loudness": True},
        }
        response = requests.post(FISH_TTS_URL, headers=headers, json=payload, timeout=75)
        if response.status_code in (401, 403):
            raise TTSError("La API key de Fish Audio no es válida o no tiene permisos.")
        if response.status_code == 402:
            raise TTSError("Fish Audio no tiene saldo/créditos disponibles.")
        if response.status_code != 200:
            detail = response.text[:180].replace("\n", " ")
            raise TTSError(f"Fish Audio respondió {response.status_code}: {detail}")
        if not response.content:
            raise TTSError("Fish Audio devolvió un audio vacío.")
        return clip_from_bytes(response.content)

    # ------------------------------- Edge TTS -----------------------------
    def _edge(self, text: str) -> AudioClip:
        import edge_tts

        voice = (self.settings.edge_voice or "es-MX-DaliaNeural").strip()
        rate = self.settings.edge_rate or "+0%"
        pitch = self.settings.edge_pitch or "+0Hz"
        if not re.fullmatch(r"[+-]\d+%", rate):
            rate = "+0%"
        if not re.fullmatch(r"[+-]\d+Hz", pitch):
            pitch = "+0Hz"

        async def _collect(audio_text: str) -> bytes:
            communicate = edge_tts.Communicate(
                audio_text,
                voice,
                rate=rate,
                pitch=pitch,
            )
            data = bytearray()
            async for chunk in communicate.stream():
                if chunk.get("type") == "audio" and chunk.get("data"):
                    data.extend(chunk["data"])
            return bytes(data)

        payload = asyncio.run(_collect(text))
        if not payload:
            raise TTSError("Edge TTS no devolvió audio.")
        return clip_from_bytes(payload)

    # ----------------------------- Windows SAPI ---------------------------
    def _sapi(self, text: str) -> AudioClip:
        if os.name != "nt":
            raise TTSError("Las voces de Windows solo están disponibles en Windows.")
        com = _co_init()
        tmp_path = Path(tempfile.gettempdir()) / f"osiris-sapi-{os.getpid()}-{id(text)}.wav"
        try:
            import win32com.client

            voice = win32com.client.Dispatch("SAPI.SpVoice")
            voices = list(voice.GetVoices())
            wanted = (self.settings.sapi_voice or "").strip().lower()
            chosen = None
            if wanted:
                for token in voices:
                    if wanted in str(token.GetDescription()).lower():
                        chosen = token
                        break
            if chosen is None:
                # Si no hay una voz elegida, preferimos una voz en español.
                preferred: list = []
                for token in voices:
                    description = str(token.GetDescription()).lower()
                    if "spanish" in description or "español" in description or "espanol" in description:
                        preferred.append(token)
                for marker in ("mexico", "méxico", "sabina"):
                    for token in preferred:
                        if marker in str(token.GetDescription()).lower():
                            chosen = token
                            break
                    if chosen:
                        break
                if chosen is None and preferred:
                    chosen = preferred[0]
            if chosen is not None:
                voice.Voice = chosen
            voice.Rate = max(-10, min(10, int(self.settings.sapi_rate)))
            voice.Volume = 100

            stream = win32com.client.Dispatch("SAPI.SpFileStream")
            stream.Open(str(tmp_path), 3, False)  # SSFMCreateForWrite
            try:
                voice.AudioOutputStream = stream
                voice.Speak(text)
            finally:
                try:
                    stream.Close()
                except Exception:
                    pass
            if not tmp_path.exists() or tmp_path.stat().st_size < 100:
                raise TTSError("La voz de Windows no generó audio.")
            data = tmp_path.read_bytes()
            return clip_from_bytes(data)
        except Exception as exc:
            if isinstance(exc, TTSError):
                raise
            raise TTSError(f"Error con la voz de Windows: {exc}") from exc
        finally:
            try:
                if tmp_path.exists():
                    tmp_path.unlink()
            except OSError:
                pass
            if com:
                try:
                    com.CoUninitialize()
                except Exception:
                    pass

    # ------------------------------- Pruebas ------------------------------
    def preview(self, text: str = EDGE_PREVIEW_TEXT) -> SynthResult:
        return self.synthesize(text)


def cached_edge_voice_list() -> list[dict[str, str]]:
    """Catálogo curado sin necesidad de internet (para el combo de Ajustes)."""
    return [
        {
            "short": short,
            "locale": "",
            "gender": "",
            "label": label,
        }
        for short, label in CURATED_EDGE_VOICES.items()
    ]
