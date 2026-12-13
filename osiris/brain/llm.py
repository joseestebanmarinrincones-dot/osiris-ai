from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import requests

from ..config import Settings
from ..logging_setup import setup_logging
from ..paths import cache_dir
from ..textutils import clean_for_speech
from .prompts import build_system_prompt, format_history

log = setup_logging()

GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class BrainError(RuntimeError):
    pass


@dataclass
class AskResult:
    text: str
    provider: str
    model: str
    used_audio: bool = False


class Brain:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def update_settings(self, settings: Settings) -> None:
        self.settings = settings

    def ask(
        self,
        question: str,
        history: list[dict[str, str]] | None = None,
        audio_wav: bytes | None = None,
        telemetry_context: str = "",
    ) -> AskResult:
        question = (question or "").strip()
        if not question and not audio_wav:
            raise BrainError("No hay ninguna pregunta.")
        if self.settings.llm_provider == "opencode":
            return self._ask_opencode(question, history or [], telemetry_context)
        return self._ask_gemini(question, history or [], audio_wav, telemetry_context)

    # ------------------------------- Gemini --------------------------------
    def _ask_gemini(
        self,
        question: str,
        history: list[dict[str, str]],
        audio_wav: bytes | None,
        telemetry_context: str,
    ) -> AskResult:
        key = self.settings.gemini_api_key.strip()
        if not key:
            raise BrainError(
                "Falta la API key de Gemini. Añádela en Ajustes, pestaña Cerebro."
            )
        model = (self.settings.gemini_model or "gemini-2.5-flash").strip()
        system = build_system_prompt(self.settings, telemetry_context)
        contents: list[dict] = []
        for item in history[-self.settings.max_history * 2 :]:
            text = (item.get("text") or "").strip()
            if not text:
                continue
            role = "user" if item.get("role") == "user" else "model"
            contents.append({"role": role, "parts": [{"text": text}]})

        parts: list[dict] = []
        if audio_wav:
            parts.append(
                {
                    "inline_data": {
                        "mime_type": "audio/wav",
                        "data": base64.b64encode(audio_wav).decode("ascii"),
                    }
                }
            )
        hint = (question or "").strip()
        if audio_wav:
            parts.append(
                {
                    "text": (
                        "Escucha la pregunta del audio y respóndela. "
                        + (f"Transcripción automática aproximada: {hint}" if hint else "")
                    )
                }
            )
        else:
            parts.append({"text": hint})
        contents.append({"role": "user", "parts": parts})

        payload: dict = {
            "system_instruction": {"parts": [{"text": system}]},
            "contents": contents,
            "generationConfig": {
                "temperature": 0.85,
                "maxOutputTokens": 420,
            },
            "safetySettings": [
                {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_ONLY_HIGH"},
                {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_ONLY_HIGH"},
                {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_ONLY_HIGH"},
                {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_ONLY_HIGH"},
            ],
        }
        if model.startswith(("gemini-2.5-flash", "gemini-3-flash")):
            payload["generationConfig"]["thinkingConfig"] = {"thinkingBudget": 0}

        url = GEMINI_ENDPOINT.format(model=model)
        headers = {"x-goog-api-key": key, "Content-Type": "application/json"}
        try:
            response = requests.post(url, headers=headers, json=payload, timeout=60)
        except requests.RequestException as exc:
            raise BrainError(f"No pude conectar con Gemini: {exc}") from exc

        if response.status_code == 400 and audio_wav:
            # Reintento sin audio: algunos modelos/regiones no aceptan audio inline.
            log.info("Gemini rechazó el audio; reintentando solo con texto.")
            return self._ask_gemini(question, history, None, telemetry_context)
        if response.status_code in (401, 403):
            raise BrainError("La API key de Gemini no es válida o no tiene permisos.")
        if response.status_code == 429:
            raise BrainError("Gemini alcanzó el límite de uso. Inténtalo en un momento.")
        if response.status_code >= 500:
            raise BrainError("Gemini no está disponible en este momento.")
        if response.status_code != 200:
            detail = ""
            try:
                detail = response.json().get("error", {}).get("message", "")
            except Exception:
                detail = response.text[:180]
            raise BrainError(f"Gemini respondió {response.status_code}: {detail}")

        try:
            data = response.json()
            candidate = data["candidates"][0]
            text = "\n".join(
                part.get("text", "") for part in candidate["content"]["parts"] if part.get("text")
            ).strip()
        except Exception as exc:
            raise BrainError("Gemini devolvió una respuesta que no pude entender.") from exc
        if not text:
            reason = ""
            try:
                reason = candidate.get("finishReason", "")
            except Exception:
                pass
            raise BrainError(
                "Gemini no devolvió texto."
                + (f" Motivo: {reason}." if reason else "")
            )
        return AskResult(
            text=clean_for_speech(text),
            provider="gemini",
            model=model,
            used_audio=bool(audio_wav),
        )

    # ------------------------------ OpenCode -------------------------------
    def _ask_opencode(
        self,
        question: str,
        history: list[dict[str, str]],
        telemetry_context: str,
    ) -> AskResult:
        command = (self.settings.opencode_command or "opencode").strip()
        resolved = shutil.which(command)
        if not resolved:
            raise BrainError(
                "No encontré OpenCode. Instálalo y ejecuta 'opencode auth login', "
                "o cambia a Gemini en Ajustes."
            )
        if resolved.lower().endswith((".cmd", ".bat")):
            candidate = Path(resolved).parent / "node_modules" / "@opencode" / "cli" / "bin" / "opencode.exe"
            if candidate.exists():
                resolved = str(candidate)
        system = build_system_prompt(self.settings, telemetry_context)
        capabilities = f"""El usuario te ha autorizado acceso completo a este PC Windows con su cuenta.
Puedes abrir y cerrar programas, descargar archivos, buscar en la web, leer y escribir archivos
y abrir ventanas del navegador. Usa tus herramientas para hacerlo de verdad.
Las imágenes se generan nativamente en Osiris antes de llegar a ti; no uses generate_image.

Reglas de actuación:
- Para abrir un programa: powershell.exe -NoProfile -Command "Start-Process 'programa_o_ruta'"
- Para cerrar un programa: powershell.exe -NoProfile -Command "Stop-Process -Name 'nombre'"
  No cierres Osiris ni procesos del sistema salvo que el usuario lo pida de forma explícita.
- Para abrir una web: powershell.exe -NoProfile -Command "Start-Process 'https://...'"
- Para descargar: powershell.exe -NoProfile -Command "Invoke-WebRequest -Uri 'URL' -OutFile 'ruta'"
- Para leer, escribir o modificar archivos usa las herramientas read/write/edit. Estás trabajando
  en la carpeta personal del usuario: {Path.home()}.
- Para buscar información actual usa la herramienta websearch. Si falla, usa webfetch con una URL
  de búsqueda o una fuente concreta.
- Antes de acciones destructivas (borrar archivos, formatear, tocar el registro, cerrar programas
  no solicitados) pide confirmación o no las ejecutes. El resto de acciones no destructivas puedes
  hacerlas sin volver a pedir permiso.
- No pidas ni muestres claves. Si algo falla, incluye el error real y el comando que falló.
- Al terminar, responde en español, breve y sin markdown, diciendo qué hiciste, el resultado y las
  rutas de archivo relevantes. La respuesta se lee en voz alta.
"""
        conversation = format_history(history, self.settings.max_history)
        prompt_parts = [system, capabilities]
        if conversation:
            prompt_parts += ["Conversación reciente:", conversation, ""]
        prompt_parts += [
            "Atiende la siguiente petición del usuario:",
            f"Usuario: {question}",
        ]
        prompt = "\n".join(prompt_parts)

        args = [resolved, "run", "--format", "json", "--auto"]
        model = (self.settings.opencode_model or "").strip()
        if model:
            args += ["--model", model]
        args.append(prompt)

        env = os.environ.copy()
        env.setdefault("NO_COLOR", "1")
        env.setdefault("OPENCODE_DISABLE_ANIMATIONS", "1")
        workdir = Path.home()
        if not workdir.is_dir():
            workdir = cache_dir() / "opencode-work"
            workdir.mkdir(parents=True, exist_ok=True)
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

        try:
            completed = subprocess.run(
                args,
                cwd=str(workdir),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=300,
                env=env,
                stdin=subprocess.DEVNULL,
                creationflags=creationflags,
            )
        except subprocess.TimeoutExpired as exc:
            raise BrainError("OpenCode tardó demasiado en completar la acción.") from exc
        except Exception as exc:
            raise BrainError(f"No pude ejecutar OpenCode: {exc}") from exc

        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "").strip()[-500:]
            raise BrainError(f"OpenCode terminó con error: {detail}")

        texts: list[str] = []
        for line in completed.stdout.splitlines():
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if event.get("type") == "text":
                part = event.get("part") or {}
                if part.get("text"):
                    texts.append(str(part["text"]))
        reply = "\n".join(texts).strip()
        if not reply:
            reply = _strip_terminal_noise(completed.stdout)
        if not reply:
            detail = (completed.stderr or "").strip()[-300:]
            raise BrainError(
                "OpenCode no devolvió una respuesta de texto."
                + (f" Detalle: {detail}" if detail else "")
            )
        return AskResult(
            text=clean_for_speech(reply),
            provider="opencode",
            model=model or "predeterminado",
        )


_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


def _strip_terminal_noise(text: str) -> str:
    text = _ANSI.sub("", text or "")
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("> "):
            continue
        if stripped.lower().startswith(("thinking", "working", "building")):
            continue
        lines.append(stripped)
    return "\n".join(lines).strip()


def test_connection(settings: Settings) -> str:
    brain = Brain(settings)
    if settings.llm_provider == "gemini" and not settings.gemini_api_key.strip():
        raise BrainError("Escribe primero tu API key de Gemini.")
    result = brain.ask(
        "Responde exactamente con estas dos palabras: conexión correcta.",
        [],
        None,
        "",
    )
    return result.text


def save_audio_sample(data: bytes) -> Path:
    handle = tempfile.NamedTemporaryFile(
        prefix="osiris-question-", suffix=".wav", delete=False, dir=str(cache_dir())
    )
    handle.write(data)
    handle.close()
    return Path(handle.name)
