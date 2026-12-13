from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import requests

from .logging_setup import setup_logging
from .paths import data_dir, updates_dir
from .version import GITHUB_REPO, LATEST_RELEASE_API, RELEASES_URL, VERSION

log = setup_logging()


@dataclass
class UpdateInfo:
    version: str
    tag: str
    name: str
    notes: str
    html_url: str
    asset_url: str | None = None
    asset_name: str | None = None
    published_at: str = ""

    @property
    def can_auto_install(self) -> bool:
        return bool(self.asset_url and (self.asset_name or "").lower().endswith(".exe"))


def parse_version(value: str) -> tuple[int, ...]:
    numbers = re.findall(r"\d+", (value or "").strip())
    return tuple(int(n) for n in numbers[:4]) if numbers else (0,)


def is_newer(latest: str, current: str) -> bool:
    return parse_version(latest) > parse_version(current)


def check_for_updates(timeout: int = 10) -> UpdateInfo | None:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "Osiris-Assistant",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    try:
        response = requests.get(LATEST_RELEASE_API, headers=headers, timeout=timeout)
    except requests.RequestException as exc:
        log.info("No se pudo comprobar actualizaciones: %s", exc)
        return None
    if response.status_code == 404:
        return None
    if response.status_code != 200:
        log.info("GitHub respondió %s al buscar actualizaciones", response.status_code)
        return None
    try:
        data = response.json()
    except Exception:
        return None
    tag = str(data.get("tag_name") or "")
    version = tag.lstrip("vV").strip()
    if not version or not is_newer(version, VERSION):
        return None

    assets = data.get("assets") or []
    chosen = None
    for asset in assets:
        name = str(asset.get("name") or "")
        if name.lower() == "osiris.exe":
            chosen = asset
            break
    if chosen is None:
        for asset in assets:
            name = str(asset.get("name") or "")
            if name.lower().endswith(".exe"):
                chosen = asset
                break

    return UpdateInfo(
        version=version,
        tag=tag,
        name=str(data.get("name") or tag),
        notes=str(data.get("body") or ""),
        html_url=str(data.get("html_url") or RELEASES_URL),
        asset_url=str(chosen.get("browser_download_url")) if chosen else None,
        asset_name=str(chosen.get("name")) if chosen else None,
        published_at=str(data.get("published_at") or ""),
    )


def download_update(info: UpdateInfo, progress=None) -> Path:
    if not info.asset_url:
        raise RuntimeError("La actualización no tiene un archivo descargable.")
    target = updates_dir() / f"osiris-{info.version}.exe"
    part = target.with_suffix(".part")
    headers = {"User-Agent": "Osiris-Assistant"}
    with requests.get(info.asset_url, headers=headers, stream=True, timeout=60) as response:
        response.raise_for_status()
        total = int(response.headers.get("Content-Length") or 0)
        downloaded = 0
        with open(part, "wb") as handle:
            for chunk in response.iter_content(chunk_size=1024 * 512):
                if not chunk:
                    continue
                handle.write(chunk)
                downloaded += len(chunk)
                if progress and total:
                    progress(int(downloaded * 100 / total), downloaded, total)
    if target.exists():
        target.unlink()
    part.replace(target)
    return target


def _powershell_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def apply_update(update_exe: Path, current_exe: Path | None = None, args: str = "--background") -> None:
    """Lanza un script que reemplaza el .exe cuando el proceso actual termine."""
    if os.name != "nt":
        raise RuntimeError("La actualización automática solo está disponible en Windows.")
    target = current_exe or Path(sys.executable).resolve()
    if not getattr(sys, "frozen", False):
        raise RuntimeError(
            "Estás ejecutando Osiris desde el código fuente. Descarga la nueva versión "
            "desde GitHub o actualiza el repositorio con git pull."
        )
    if target.resolve() == update_exe.resolve():
        raise RuntimeError("El archivo de actualización es el ejecutable actual.")
    script = updates_dir() / f"apply-update-{int(time.time())}.ps1"
    pid = os.getpid()
    new_q = _powershell_quote(str(update_exe))
    target_q = _powershell_quote(str(target))
    args_q = _powershell_quote(args)
    script.write_text(
        f"""$ErrorActionPreference = 'SilentlyContinue'
$targetPid = {pid}
for ($i = 0; $i -lt 60; $i++) {{
    $proc = Get-Process -Id $targetPid -ErrorAction SilentlyContinue
    if (-not $proc) {{ break }}
    Start-Sleep -Milliseconds 500
}}
$new = {new_q}
$target = {target_q}
$launchArgs = {args_q}
$copied = $false
try {{
    Copy-Item -LiteralPath $new -Destination $target -Force -ErrorAction Stop
    $copied = $true
}} catch {{
    $copied = $false
}}
if ($copied) {{
    Start-Process -FilePath $target -ArgumentList $launchArgs
    Start-Sleep -Milliseconds 800
    Remove-Item -LiteralPath $new -Force -ErrorAction SilentlyContinue
}} else {{
    Start-Process -FilePath $new -ArgumentList $launchArgs
}}
Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue
""",
        encoding="utf-8",
    )
    creationflags = 0
    if os.name == "nt":
        creationflags = subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS
    subprocess.Popen(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-WindowStyle",
            "Hidden",
            "-File",
            str(script),
        ],
        cwd=str(data_dir()),
        creationflags=creationflags,
        close_fds=True,
    )


def check_async(callback) -> None:
    def worker() -> None:
        info = check_for_updates()
        callback(info)

    threading.Thread(target=worker, daemon=True, name="osiris-update-check").start()


def release_page() -> str:
    return RELEASES_URL


def repo_page() -> str:
    return f"https://github.com/{GITHUB_REPO}"
