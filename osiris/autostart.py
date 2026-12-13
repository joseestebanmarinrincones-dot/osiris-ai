from __future__ import annotations

import os
import sys
from pathlib import Path

from .paths import is_frozen


def _run_key():
    import winreg

    return winreg.OpenKey(
        winreg.HKEY_CURRENT_USER,
        r"Software\Microsoft\Windows\CurrentVersion\Run",
        0,
        winreg.KEY_READ | winreg.KEY_WRITE,
    )


def _command() -> str:
    if is_frozen():
        return f'"{Path(sys.executable).resolve()}" --background'
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    launcher = Path(__file__).resolve().parent.parent / "Osiris.pyw"
    return f'"{pythonw}" "{launcher}" --background'


def is_enabled() -> bool:
    if os.name != "nt":
        return False
    try:
        import winreg

        with _run_key() as key:
            value, _ = winreg.QueryValueEx(key, "Osiris")
            return bool(value)
    except Exception:
        return False


def set_enabled(enabled: bool) -> None:
    if os.name != "nt":
        return
    import winreg

    with _run_key() as key:
        if enabled:
            winreg.SetValueEx(key, "Osiris", 0, winreg.REG_SZ, _command())
        else:
            try:
                winreg.DeleteValue(key, "Osiris")
            except FileNotFoundError:
                pass
