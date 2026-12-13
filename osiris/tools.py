from __future__ import annotations

import os
import shutil
import time
import uuid
from pathlib import Path
from urllib.parse import quote

import requests

from .paths import data_dir, resource_path


def tools_dir() -> Path:
    path = data_dir() / "tools"
    path.mkdir(parents=True, exist_ok=True)
    return path


def ensure_helper_tools() -> Path:
    """Copia las herramientas empaquetadas a una ruta fija para OpenCode."""
    target = tools_dir()
    source = resource_path("assets", "tools")
    if source.is_dir():
        for entry in source.iterdir():
            if entry.is_file():
                try:
                    shutil.copy2(entry, target / entry.name)
                except OSError:
                    continue
    return target


def image_helper_path() -> Path:
    return tools_dir() / "imagegen.ps1"


def generate_image_pollinations(
    prompt: str,
    width: int = 1024,
    height: int = 1024,
    open_image: bool = True,
) -> Path:
    """Genera una imagen con Pollinations (gratis, sin clave) y la abre."""
    prompt = (prompt or "").strip()
    if not prompt:
        raise ValueError("La descripción de la imagen está vacía.")
    encoded = quote(prompt, safe="")
    url = f"https://image.pollinations.ai/prompt/{encoded}"
    params = {
        "width": width,
        "height": height,
        "nologo": "true",
        "model": "flux",
    }
    try:
        response = requests.get(
            url,
            params=params,
            timeout=(15, 150),
            headers={"User-Agent": "Osiris/1.0.3"},
        )
    except requests.RequestException as exc:
        raise RuntimeError(f"No pude conectar con el generador de imágenes: {exc}") from exc

    if response.status_code == 402:
        detail = ""
        try:
            detail = response.json().get("error", {}).get("message", "")
        except Exception:
            pass
        if "limit" in detail.lower():
            raise RuntimeError(
                "El generador gratuito permite una imagen cada 45 segundos. "
                "Espera un momento y vuelve a pedírmela."
            )
        raise RuntimeError(
            "El generador de imágenes pide una cuenta o créditos. " + detail
        )
    if response.status_code >= 400:
        detail = response.text[:200].replace("\n", " ")
        raise RuntimeError(f"El generador de imágenes respondió {response.status_code}: {detail}")
    if len(response.content) < 1000:
        raise RuntimeError("El generador devolvió una imagen vacía.")

    target_dir = Path.home() / "Pictures" / "Osiris"
    target_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    suffix = uuid.uuid4().hex[:6]
    path = target_dir / f"osiris-{stamp}-{suffix}.jpg"
    path.write_bytes(response.content)
    if open_image:
        try:
            os.startfile(str(path))
        except Exception:
            pass
    return path

