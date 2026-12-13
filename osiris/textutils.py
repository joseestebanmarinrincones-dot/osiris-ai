from __future__ import annotations

import re
import unicodedata


def normalize_text(text: str) -> str:
    """Minúsculas, sin acentos y sin puntuación, para comparar frases."""
    text = unicodedata.normalize("NFKD", (text or "").lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^a-z0-9ñü]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            insert = current[j - 1] + 1
            delete = previous[j] + 1
            replace = previous[j - 1] + (ca != cb)
            current.append(min(insert, delete, replace))
        previous = current
    return previous[-1]


def contains_wake(text: str, wake_word: str = "osiris") -> bool:
    """Detecta el nombre de activación incluso con pequeñas variaciones de Vosk."""
    wake = normalize_text(wake_word)
    if not wake:
        return False
    norm = normalize_text(text)
    if not norm:
        return False

    compact = norm.replace(" ", "")
    if compact in {
        wake,
        f"hey{wake}",
        f"oye{wake}",
        f"hola{wake}",
        f"eh{wake}",
        f"{wake}ya",
        "osis",
        "osiri",
    }:
        return True
    if compact.startswith(f"hey{wake}") or compact.startswith(f"oye{wake}"):
        return True

    tokens = norm.split()
    for token in tokens:
        if token == wake:
            return True
        if len(token) >= max(5, len(wake) - 1) and levenshtein(token, wake) <= 1:
            return True

    # "o siris" / "o si ris" pueden aparecer separados por Vosk.
    for i in range(len(tokens) - 1):
        joined = tokens[i] + tokens[i + 1]
        if joined == wake:
            return True
    return False


_WAKE_PATTERN = re.compile(
    r"(?i)(?:\b(?:oye|hey|hola|eh)\b[\s,]*)?"
    r"(?:\bosiris\b|\bosis\b|\bo\s+siris\b|\bo\s+si\s+ris\b)"
    r"[\s,.;:!?¿¡-]*"
)


def strip_wake(text: str, wake_word: str = "osiris") -> str:
    """Quita el nombre de activación (la primera aparición)."""
    if not text:
        return ""
    cleaned = _WAKE_PATTERN.sub("", text, count=1)
    if normalize_text(wake_word) != "osiris":
        # Por si el usuario configura otra palabra que Vosk escribe junta.
        cleaned = re.sub(re.escape(wake_word), "", cleaned, count=1, flags=re.IGNORECASE)
    cleaned = re.sub(r"^[\s,.;:!?¿¡-]+", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def clean_for_speech(text: str) -> str:
    """Deja un texto apto para TTS, sin markdown ni URLs."""
    text = text or ""
    text = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[*_#>~|]+", " ", text)
    text = text.replace("&", " y ")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def chunk_text(text: str, max_len: int = 320) -> list[str]:
    """Divide una respuesta larga en trozos naturales para el TTS."""
    text = clean_for_speech(text)
    if not text:
        return []
    if len(text) <= max_len:
        return [text]

    sentences = re.split(r"(?<=[.!?…])\s+", text)
    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        if len(sentence) > max_len:
            words = sentence.split()
            for word in words:
                if current and len(current) + 1 + len(word) > max_len:
                    chunks.append(current)
                    current = word
                else:
                    current = f"{current} {word}".strip()
            continue
        if current and len(current) + 1 + len(sentence) > max_len:
            chunks.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        chunks.append(current)
    return [c for c in chunks if c]


def shorten(text: str, limit: int = 300) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return cut + "…"
