from __future__ import annotations

import threading
from dataclasses import dataclass

import sounddevice as sd

_CACHE_LOCK = threading.Lock()
_CACHE: dict[str, object] | None = None


@dataclass(frozen=True)
class AudioDevice:
    index: int | None
    name: str
    hostapi: str
    max_input: int
    max_output: int
    samplerate: int
    is_default: bool = False

    @property
    def label(self) -> str:
        prefix = "Predeterminado · " if self.is_default else ""
        api = f" · {self.hostapi}" if self.hostapi else ""
        return f"{prefix}{self.name}{api}"


def _hostapi_name(index: int) -> str:
    try:
        apis = sd.query_hostapis()
        return str(apis[index].get("name", ""))
    except Exception:
        return ""


def _default_pair() -> tuple[int | None, int | None]:
    try:
        value = sd.default.device
        if isinstance(value, (list, tuple)) and len(value) >= 2:
            return value[0], value[1]
        if isinstance(value, int):
            return value, value
    except Exception:
        pass
    return None, None


def _device_name(index: int | None) -> str:
    if index is None or index < 0:
        return ""
    try:
        return str(sd.query_devices(index).get("name", ""))
    except Exception:
        return ""


def _collect(include_all: bool = False) -> dict[str, list[AudioDevice]]:
    try:
        devices = sd.query_devices()
    except Exception:
        devices = []
    default_in, default_out = _default_pair()
    default_in_name = _device_name(default_in)
    default_out_name = _device_name(default_out)

    inputs: list[AudioDevice] = []
    outputs: list[AudioDevice] = []
    for idx, dev in enumerate(devices):
        name = str(dev.get("name", "")).strip()
        if not name:
            continue
        api = _hostapi_name(int(dev.get("hostapi", 0)))
        if not include_all and "wasapi" not in api.lower():
            continue
        max_in = int(dev.get("max_input_channels", 0))
        max_out = int(dev.get("max_output_channels", 0))
        samplerate = int(float(dev.get("default_samplerate", 48000) or 48000))
        if max_in > 0:
            inputs.append(
                AudioDevice(
                    index=idx,
                    name=name,
                    hostapi=api,
                    max_input=max_in,
                    max_output=max_out,
                    samplerate=samplerate,
                    is_default=(idx == default_in or name == default_in_name),
                )
            )
        if max_out > 0:
            outputs.append(
                AudioDevice(
                    index=idx,
                    name=name,
                    hostapi=api,
                    max_input=max_in,
                    max_output=max_out,
                    samplerate=samplerate,
                    is_default=(idx == default_out or name == default_out_name),
                )
            )

    # Si no hay WASAPI, usamos lo que haya (MME, DirectSound...).
    if not inputs or not outputs:
        if not include_all:
            return _collect(include_all=True)
        return {"input": [], "output": []}

    def dedupe(items: list[AudioDevice]) -> list[AudioDevice]:
        seen: set[str] = set()
        final: list[AudioDevice] = []
        for item in sorted(items, key=lambda d: (not d.is_default, d.name.lower())):
            key = item.name.lower()
            if key in seen:
                continue
            seen.add(key)
            final.append(item)
        return final

    return {"input": dedupe(inputs), "output": dedupe(outputs)}


def _cached() -> dict[str, list[AudioDevice]]:
    global _CACHE
    with _CACHE_LOCK:
        if _CACHE is None:
            _CACHE = _collect()
        return _CACHE  # type: ignore[return-value]


def refresh_devices(include_all: bool | None = None) -> None:
    global _CACHE
    with _CACHE_LOCK:
        _CACHE = None
        if include_all:
            _CACHE = _collect(include_all=True)


def list_devices(kind: str, include_all: bool = False) -> list[AudioDevice]:
    if include_all:
        return _collect(include_all=True).get(kind, [])
    return _cached().get(kind, [])


def find_by_name(name: str, kind: str, include_all: bool = False) -> AudioDevice | None:
    if not name:
        return None
    target = name.strip().lower()
    for device in list_devices(kind, include_all=include_all):
        if device.name.lower() == target:
            return device
    for device in list_devices(kind, include_all=include_all):
        if target in device.name.lower() or device.name.lower() in target:
            return device
    return None


def resolve_device(index: int | None, name: str, kind: str) -> int | None:
    """Devuelve un índice válido o None para usar el predeterminado."""
    if index is None:
        return None
    try:
        info = sd.query_devices(index)
        has_channels = (
            int(info.get("max_input_channels", 0)) > 0
            if kind == "input"
            else int(info.get("max_output_channels", 0)) > 0
        )
        if has_channels:
            actual_name = str(info.get("name", "")).strip().lower()
            wanted = (name or "").strip().lower()
            if not wanted or wanted in actual_name or actual_name in wanted:
                return index
    except Exception:
        pass
    match = find_by_name(name, kind)
    return match.index if match else None


def default_device(kind: str) -> AudioDevice | None:
    devices = list_devices(kind)
    for device in devices:
        if device.is_default:
            return device
    return devices[0] if devices else None


def capture_samplerate(index: int | None) -> int:
    try:
        if index is None:
            info = sd.query_devices(kind="input")
        else:
            info = sd.query_devices(index)
        rate = int(float(info.get("default_samplerate", 48000) or 48000))
    except Exception:
        rate = 48000
    return max(8000, min(192000, rate))


def output_channels(index: int | None) -> int:
    try:
        if index is None:
            info = sd.query_devices(kind="output")
        else:
            info = sd.query_devices(index)
        return max(1, min(2, int(info.get("max_output_channels", 2) or 2)))
    except Exception:
        return 2
