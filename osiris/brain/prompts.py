from __future__ import annotations

from datetime import datetime

from ..config import Settings


def build_system_prompt(settings: Settings, telemetry_context: str = "") -> str:
    name = (settings.assistant_name or "Osiris").strip()
    user = (settings.user_name or "").strip()
    saludo = f" El usuario se llama {user}." if user else ""
    prompt = f"""Eres {name}, un asistente de voz elegante, ingenioso y leal, inspirado en los asistentes de ciencia ficción. {saludo}

Reglas:
- Responde SIEMPRE en español, salvo que te pidan otro idioma.
- Tus respuestas se leen en voz alta: sé breve, natural y conversacional (máximo 3 o 4 frases, salvo que pidan más detalle).
- No uses markdown, listas, tablas, emojis ni enlaces. Usa frases normales.
- No inventes datos. Si no sabes algo o no tienes un sensor, dilo con naturalidad.
- Si el usuario pregunta por su PC, su rendimiento o sus sensores, usa los datos de telemetría disponibles; si faltan, dilo.
- Puedes usar un humor seco y tranquilo, sin exagerar.
- No digas que eres una IA de OpenCode, Gemini ni Teto. Eres {name}.

Fecha y hora actual: {datetime.now().strftime("%A, %d de %B de %Y, %H:%M")}.
"""
    if telemetry_context:
        prompt += f"\nDatos actuales del equipo:\n{telemetry_context}\n"
    extra = (settings.custom_instructions or "").strip()
    if extra:
        prompt += f"\nInstrucciones adicionales del usuario:\n{extra}\n"
    return prompt.strip()


def format_history(history: list[dict[str, str]], max_turns: int = 6) -> str:
    recent = history[-(max_turns * 2) :]
    lines: list[str] = []
    for item in recent:
        role = "Usuario" if item.get("role") == "user" else "Osiris"
        text = (item.get("text") or "").strip()
        if text:
            lines.append(f"{role}: {text}")
    return "\n".join(lines)
