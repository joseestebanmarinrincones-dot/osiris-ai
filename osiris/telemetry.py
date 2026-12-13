from __future__ import annotations

import ctypes
import os
import platform
import threading
import time
from ctypes import c_char, c_int, c_longlong, c_uint, c_ulonglong, c_void_p, byref, sizeof
from dataclasses import dataclass, field
from pathlib import Path

import psutil
from PySide6.QtCore import QObject, Signal

from .logging_setup import setup_logging

log = setup_logging()

WINDOWS = os.name == "nt"


@dataclass
class FanInfo:
    name: str
    rpm: int | None = None
    percent: int | None = None


@dataclass
class TelemetrySnapshot:
    cpu_percent: float = 0.0
    cpu_temp: float | None = None
    cpu_freq_ghz: float | None = None
    cpu_name: str = ""
    ram_percent: float = 0.0
    ram_used_gb: float = 0.0
    ram_total_gb: float = 0.0
    gpu_name: str = ""
    gpu_percent: float | None = None
    gpu_temp: float | None = None
    gpu_hotspot: float | None = None
    gpu_power: float | None = None
    gpu_fan_rpm: int | None = None
    gpu_fan_percent: int | None = None
    vram_used_gb: float | None = None
    vram_total_gb: float | None = None
    fans: list[FanInfo] = field(default_factory=list)
    source: str = ""
    timestamp: float = field(default_factory=time.time)

    @property
    def gpu_temp_text(self) -> str:
        if self.gpu_temp is None:
            return "—"
        return f"{self.gpu_temp:.0f}°C"


def _gb(value: float | int | None) -> float | None:
    if value is None:
        return None
    return round(float(value) / (1024**3), 1)


# ---------------------------------------------------------------- NVIDIA NVML
class _NvmlUtilization(ctypes.Structure):
    _fields_ = [("gpu", c_uint), ("memory", c_uint)]


class _NvmlMemory(ctypes.Structure):
    _fields_ = [("total", c_ulonglong), ("free", c_ulonglong), ("used", c_ulonglong)]


class NvidiaGpu:
    def __init__(self) -> None:
        self._lib = None
        self._handle = c_void_p()
        self._name = ""
        self._ok = False
        if not WINDOWS:
            return
        for dll in ("nvml.dll", r"C:\Program Files\NVIDIA Corporation\NVSMI\nvml.dll"):
            try:
                self._lib = ctypes.WinDLL(dll)
                break
            except OSError:
                continue
        if self._lib is None:
            return
        try:
            lib = self._lib
            lib.nvmlInit_v2()
            count = c_uint()
            lib.nvmlDeviceGetCount_v2(byref(count))
            if count.value <= 0:
                return
            lib.nvmlDeviceGetHandleByIndex_v2(0, byref(self._handle))
            name_buf = ctypes.create_string_buffer(96)
            lib.nvmlDeviceGetName(self._handle, name_buf, 96)
            self._name = name_buf.value.decode("utf-8", "replace")
            self._ok = True
        except Exception as exc:
            log.debug("NVML no disponible: %s", exc)
            self._ok = False

    @property
    def available(self) -> bool:
        return self._ok

    def read(self) -> dict:
        data: dict = {"source": "NVML", "gpu_name": self._name}
        if not self._ok or self._lib is None:
            return data
        lib = self._lib
        try:
            util = _NvmlUtilization()
            if lib.nvmlDeviceGetUtilizationRates(self._handle, byref(util)) == 0:
                data["gpu_percent"] = float(util.gpu)
            temp = c_uint()
            if lib.nvmlDeviceGetTemperature(self._handle, 0, byref(temp)) == 0:
                data["gpu_temp"] = float(temp.value)
            fan = c_uint()
            if lib.nvmlDeviceGetFanSpeed(self._handle, byref(fan)) == 0:
                data["gpu_fan_percent"] = int(fan.value)
            mem = _NvmlMemory()
            if lib.nvmlDeviceGetMemoryInfo(self._handle, byref(mem)) == 0:
                data["vram_total_gb"] = round(mem.total / 1024**3, 1)
                data["vram_used_gb"] = round(mem.used / 1024**3, 1)
            power = c_uint()
            if lib.nvmlDeviceGetPowerUsage(self._handle, byref(power)) == 0:
                data["gpu_power"] = round(power.value / 1000.0, 0)
        except Exception:
            pass
        return data


# ------------------------------------------------------------------- AMD ADL
class _AdlSingleSensor(ctypes.Structure):
    _fields_ = [("supported", c_int), ("value", c_int)]


class _AdlPmLogOutput(ctypes.Structure):
    _fields_ = [("size", c_int), ("sensors", _AdlSingleSensor * 256)]


class _AdlMemoryInfo(ctypes.Structure):
    _fields_ = [
        ("iMemorySize", c_longlong),
        ("strMemoryType", c_char * 256),
        ("iMemoryBandwidth", c_longlong),
    ]


class AmdGpu:
    AMDLIB = "atiadlxx.dll"

    def __init__(self) -> None:
        self._lib = None
        self._context = c_void_p()
        self._adapter = 0
        self._name = "AMD Radeon"
        self._memory_total_gb: float | None = None
        self._memory_type = ""
        self._ok = False
        self._malloc_cb = None
        if not WINDOWS:
            return
        try:
            lib = ctypes.WinDLL(self.AMDLIB)
            msvcrt = ctypes.CDLL("msvcrt")
        except OSError:
            return
        try:
            msvcrt.malloc.argtypes = [ctypes.c_size_t]
            msvcrt.malloc.restype = c_void_p
            callback_type = ctypes.WINFUNCTYPE(c_void_p, c_int)

            def _alloc(size: int):
                return msvcrt.malloc(size)

            self._malloc_cb = callback_type(_alloc)
            if lib.ADL2_Main_Control_Create(self._malloc_cb, 1, byref(self._context)) != 0:
                return
            caps_supported = c_int()
            caps_enabled = c_int()
            version = c_int()
            if lib.ADL2_Overdrive_Caps(
                self._context,
                0,
                byref(caps_supported),
                byref(caps_enabled),
                byref(version),
            ) != 0:
                return
            if version.value < 8:
                return
            info = _AdlMemoryInfo()
            if lib.ADL2_Adapter_MemoryInfo_Get(self._context, 0, byref(info)) == 0:
                self._memory_total_gb = round(info.iMemorySize / 1024**3, 1)
                if info.strMemoryType:
                    self._memory_type = info.strMemoryType.decode("ascii", "replace").strip("\x00")
            self._lib = lib
            self._ok = True
        except Exception as exc:
            log.debug("ADL no disponible: %s", exc)

    @property
    def available(self) -> bool:
        return self._ok

    def read(self) -> dict:
        data: dict = {
            "source": "ADL",
            "gpu_name": self._name,
            "vram_total_gb": self._memory_total_gb,
        }
        if not self._ok or self._lib is None:
            return data
        try:
            output = _AdlPmLogOutput()
            output.size = sizeof(output)
            if self._lib.ADL2_New_QueryPMLogData_Get(self._context, self._adapter, byref(output)) != 0:
                return data
            sensors = output.sensors

            def value(index: int) -> int | None:
                if 0 <= index < 256 and sensors[index].supported:
                    return int(sensors[index].value)
                return None

            edge = value(8)
            hotspot = value(27)
            fan_rpm = value(14)
            fan_pct = value(15)
            activity = value(19)
            power = value(23)
            if hotspot is not None:
                data["gpu_hotspot"] = float(hotspot)
            if edge is not None:
                data["gpu_temp"] = float(edge)
            elif hotspot is not None:
                data["gpu_temp"] = float(hotspot)
            if fan_rpm is not None:
                data["gpu_fan_rpm"] = fan_rpm
            if fan_pct is not None:
                data["gpu_fan_percent"] = fan_pct
            if activity is not None:
                data["gpu_percent"] = float(activity)
            if power is not None:
                data["gpu_power"] = float(power)
            used_mb = c_int()
            if self._lib.ADL2_Adapter_DedicatedVRAMUsage_Get(
                self._context, self._adapter, byref(used_mb)
            ) == 0:
                data["vram_used_gb"] = round(used_mb.value / 1024.0, 1)
        except Exception:
            pass
        return data


# ------------------------------------------------------------------ Windows
def _cpu_name() -> str:
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "ProcessorNameString")
            return str(value).strip()
    except Exception:
        return platform.processor() or "CPU"


def _wmi_sensor_data() -> dict:
    """Temperaturas/ventiladores de LibreHardwareMonitor u OpenHardwareMonitor (WMI antiguo)."""
    data: dict = {"cpu_temp_candidates": [], "fans": []}
    if not WINDOWS:
        return data
    try:
        import win32com.client
    except Exception:
        return data
    try:
        locator = win32com.client.Dispatch("WbemScripting.SWbemLocator")
        for namespace in ("root\\LibreHardwareMonitor", "root\\OpenHardwareMonitor"):
            try:
                service = locator.ConnectServer(".", namespace)
                sensors = service.ExecQuery(
                    "SELECT Name, SensorType, Value FROM Sensor "
                    "WHERE SensorType='Temperature' OR SensorType='Fan' OR SensorType='Control'"
                )
            except Exception:
                continue
            for sensor in sensors:
                try:
                    name = str(sensor.Name)
                    stype = str(sensor.SensorType)
                    value = float(sensor.Value)
                except Exception:
                    continue
                lowered = name.lower()
                if stype.lower() == "temperature" and "cpu" in lowered and "gpu" not in lowered:
                    if value > 0:
                        data["cpu_temp_candidates"].append((name, value))
                elif stype.lower() == "fan" and "gpu" not in lowered:
                    if value > 0:
                        data["fans"].append(FanInfo(name=name, rpm=int(value)))
        # Zona térmica ACPI (funciona en algunos portátiles).
        if not data["cpu_temp_candidates"]:
            try:
                service = locator.ConnectServer(".", "root\\WMI")
                zones = service.ExecQuery("SELECT CurrentTemperature FROM MSAcpi_ThermalZoneTemperature")
                for zone in zones:
                    kelvin = float(zone.CurrentTemperature) / 10.0
                    celsius = kelvin - 273.15
                    if 10 < celsius < 120:
                        data["cpu_temp_candidates"].append(("ACPI", celsius))
            except Exception:
                pass
    except Exception:
        pass
    finally:
        # Ayuda al GC a soltar los objetos COM en este mismo hilo.
        try:
            sensors = None
            service = None
            locator = None
        except Exception:
            pass
    return data


def _lhm_http_sensor_data() -> dict:
    """Sensores de LibreHardwareMonitor desde su servidor web (data.json, puerto 8085)."""
    data: dict = {"cpu_temp_candidates": [], "fans": []}
    try:
        import requests

        response = requests.get("http://127.0.0.1:8085/data.json", timeout=0.7)
        if response.status_code != 200:
            return data
        root = response.json()
    except Exception:
        return data

    def number(value: str) -> float | None:
        import re

        match = re.search(r"[-+]?\d+(?:[.,]\d+)?", value or "")
        if not match:
            return None
        try:
            return float(match.group(0).replace(",", "."))
        except ValueError:
            return None

    def walk(node: dict, parents: list[str]) -> None:
        try:
            text = str(node.get("Text") or node.get("text") or "")
            value = str(node.get("Value") or node.get("value") or "")
            children = node.get("Children") or node.get("children") or []
        except Exception:
            return
        if children:
            for child in children:
                if isinstance(child, dict):
                    walk(child, parents + [text] if text else parents)
            return
        lowered = " ".join(parents[-3:] + [text]).lower()
        if "gpu" in lowered:
            return
        if "°c" in value.lower() or " c" in value.lower():
            if "cpu" in lowered or "tctl" in lowered or "tdie" in lowered or "ryzen" in lowered:
                parsed = number(value)
                if parsed is not None and 10 < parsed < 130:
                    data["cpu_temp_candidates"].append((text, parsed))
        elif "rpm" in value.lower():
            parsed = number(value)
            if parsed is not None and 0 < parsed < 20000:
                label = text
                if parents and parents[-1].lower() not in {"motherboard", "computer"}:
                    label = f"{parents[-1]} · {text}"
                data["fans"].append(FanInfo(name=label, rpm=int(parsed)))

    if isinstance(root, dict):
        walk(root, [])
    return data


def _advanced_sensor_data() -> dict:
    merged: dict = {"cpu_temp_candidates": [], "fans": []}
    has_http = False
    try:
        http_data = _lhm_http_sensor_data()
        if http_data["cpu_temp_candidates"] or http_data["fans"]:
            has_http = True
        merged["cpu_temp_candidates"].extend(http_data["cpu_temp_candidates"])
        merged["fans"].extend(http_data["fans"])
    except Exception:
        pass
    try:
        wmi_data = _wmi_sensor_data()
        if not has_http:
            merged["cpu_temp_candidates"].extend(wmi_data["cpu_temp_candidates"])
            merged["fans"].extend(wmi_data["fans"])
    except Exception:
        pass
    # Deduplicar por nombre y valor.
    merged["cpu_temp_candidates"] = list(dict.fromkeys(merged["cpu_temp_candidates"]))
    unique_fans = []
    seen = set()
    for fan in merged["fans"]:
        key = (fan.name, fan.rpm)
        if key in seen:
            continue
        seen.add(key)
        unique_fans.append(fan)
    merged["fans"] = unique_fans
    return merged


class TelemetryMonitor(QObject):
    updated = Signal(object)

    def __init__(self, interval: float = 2.0, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.interval = max(0.8, interval)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._nvidia: NvidiaGpu | None = None
        self._amd: AmdGpu | None = None
        self._cpu_name = _cpu_name()
        self._last_wmi = 0.0
        self._wmi_cache: dict = {}
        self._latest: TelemetrySnapshot | None = None
        self._lock = threading.Lock()

    @property
    def latest(self) -> TelemetrySnapshot | None:
        with self._lock:
            return self._latest

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="osiris-telemetry")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None

    def _run(self) -> None:
        self._nvidia = NvidiaGpu()
        self._amd = AmdGpu()
        if not (self._nvidia and self._nvidia.available) and not (self._amd and self._amd.available):
            log.info("No se detectó API de GPU; telemetría básica.")
        com_ready = False
        if WINDOWS:
            try:
                import pythoncom

                pythoncom.CoInitialize()
                com_ready = True
            except Exception:
                pass
        psutil.cpu_percent(interval=None)
        # Primera muestra de WMI (si existe LibreHardwareMonitor).
        self._refresh_wmi(force=True)
        try:
            while not self._stop.is_set():
                try:
                    snapshot = self._collect()
                    with self._lock:
                        self._latest = snapshot
                    self.updated.emit(snapshot)
                except Exception:
                    log.exception("Error recogiendo telemetría")
                self._stop.wait(self.interval)
        finally:
            if com_ready:
                try:
                    import pythoncom

                    pythoncom.CoUninitialize()
                except Exception:
                    pass

    def _refresh_wmi(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last_wmi < 6.0:
            return
        self._last_wmi = now
        try:
            self._wmi_cache = _advanced_sensor_data()
        except Exception:
            self._wmi_cache = {"cpu_temp_candidates": [], "fans": []}

    def _collect(self) -> TelemetrySnapshot:
        now = time.time()
        cpu_percent = float(psutil.cpu_percent(interval=None))
        memory = psutil.virtual_memory()
        freq = psutil.cpu_freq()
        cpu_freq = round(freq.current / 1000.0, 2) if freq and freq.current else None

        snapshot = TelemetrySnapshot(
            cpu_percent=cpu_percent,
            cpu_name=self._cpu_name,
            cpu_freq_ghz=cpu_freq,
            ram_percent=float(memory.percent),
            ram_used_gb=round(memory.used / 1024**3, 1),
            ram_total_gb=round(memory.total / 1024**3, 1),
            timestamp=now,
        )

        self._refresh_wmi()
        cpu_temps = self._wmi_cache.get("cpu_temp_candidates", [])
        if cpu_temps:
            preferred = sorted(cpu_temps, key=lambda item: ("package" not in item[0].lower(), -item[1]))
            snapshot.cpu_temp = round(preferred[0][1], 1)

        gpu: dict = {}
        if self._nvidia and self._nvidia.available:
            gpu = self._nvidia.read()
        if gpu.get("gpu_percent") is None and self._amd and self._amd.available:
            amd = self._amd.read()
            gpu.update({k: v for k, v in amd.items() if v is not None})
        if not gpu:
            gpu = self._read_windows_gpu()

        windows_gpu_name = self._read_windows_gpu().get("gpu_name") or ""
        gpu_name = str(gpu.get("gpu_name") or "")
        if not gpu_name or gpu_name.strip().lower() in {"amd radeon", "amd"}:
            gpu_name = windows_gpu_name
        snapshot.gpu_name = gpu_name
        snapshot.gpu_percent = gpu.get("gpu_percent")
        snapshot.gpu_temp = gpu.get("gpu_temp")
        snapshot.gpu_hotspot = gpu.get("gpu_hotspot")
        snapshot.gpu_power = gpu.get("gpu_power")
        snapshot.gpu_fan_rpm = gpu.get("gpu_fan_rpm")
        snapshot.gpu_fan_percent = gpu.get("gpu_fan_percent")
        snapshot.vram_used_gb = gpu.get("vram_used_gb")
        snapshot.vram_total_gb = gpu.get("vram_total_gb")
        snapshot.source = str(gpu.get("source") or "")

        fans: list[FanInfo] = list(self._wmi_cache.get("fans", []))
        if snapshot.gpu_fan_rpm is not None or snapshot.gpu_fan_percent is not None:
            fans.insert(
                0,
                FanInfo(
                    name="GPU",
                    rpm=snapshot.gpu_fan_rpm,
                    percent=snapshot.gpu_fan_percent,
                ),
            )
        snapshot.fans = fans
        return snapshot

    @staticmethod
    def _read_windows_gpu() -> dict:
        """Nombre de la GPU principal desde el registro (fallback)."""
        name = ""
        try:
            import winreg

            base = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as root:
                for index in range(8):
                    try:
                        with winreg.OpenKey(root, f"{index:04d}") as key:
                            value, _ = winreg.QueryValueEx(key, "DriverDesc")
                            candidate = str(value)
                            if candidate and (
                                "radeon" in candidate.lower()
                                or "nvidia" in candidate.lower()
                                or "intel" in candidate.lower()
                            ):
                                name = candidate
                                break
                    except OSError:
                        continue
        except Exception:
            pass
        return {"gpu_name": name, "source": "Windows"}
