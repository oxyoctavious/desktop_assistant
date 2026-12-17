"""Zero-token live PC telemetry (CPU, RAM, disk, battery, network, uptime) via Windows APIs."""

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import os
import shutil
import socket
import sys
import time
from typing import Optional


class _FILETIME(ctypes.Structure):
    _fields_ = [
        ("dwLowDateTime", wintypes.DWORD),
        ("dwHighDateTime", wintypes.DWORD),
    ]


class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", wintypes.DWORD),
        ("dwMemoryLoad", wintypes.DWORD),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


class _SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_byte),
        ("BatteryFlag", ctypes.c_byte),
        ("BatteryLifePercent", ctypes.c_byte),
        ("SystemStatusFlag", ctypes.c_byte),
        ("BatteryLifeTime", wintypes.DWORD),
        ("BatteryFullLifeTime", wintypes.DWORD),
    ]


@dataclass(frozen=True)
class SystemSnapshot:
    cpu_percent: Optional[float]
    ram_percent: Optional[float]
    ram_used_gb: Optional[float]
    ram_total_gb: Optional[float]
    disk_free_gb: float
    disk_total_gb: float
    battery_percent: Optional[int]
    charging: Optional[bool]
    online: bool
    uptime_hours: Optional[float]


class SystemTelemetry:
    """Reads live host diagnostics quickly with zero external dependencies."""

    def __init__(self) -> None:
        self._prev_cpu: Optional[tuple[int, int, int]] = None

    @staticmethod
    def _ft_to_int(ft: _FILETIME) -> int:
        return (ft.dwHighDateTime << 32) | ft.dwLowDateTime

    def _read_cpu_times(self) -> Optional[tuple[int, int, int]]:
        if sys.platform != "win32":
            return None
        idle, kernel, user = _FILETIME(), _FILETIME(), _FILETIME()
        ok = ctypes.windll.kernel32.GetSystemTimes(
            ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
        )
        if not ok:
            return None
        return (self._ft_to_int(idle), self._ft_to_int(kernel), self._ft_to_int(user))

    def get_cpu_percent(self) -> Optional[float]:
        if sys.platform != "win32":
            return None
        if self._prev_cpu is None:
            self._prev_cpu = self._read_cpu_times()
            time.sleep(0.05)
        cur = self._read_cpu_times()
        if self._prev_cpu is None or cur is None:
            return None

        idle_d = cur[0] - self._prev_cpu[0]
        kernel_d = cur[1] - self._prev_cpu[1]
        user_d = cur[2] - self._prev_cpu[2]
        self._prev_cpu = cur

        total = kernel_d + user_d
        if total <= 0:
            return 0.0
        busy = max(0, total - idle_d)
        return round((busy / total) * 100.0, 1)

    @staticmethod
    def get_memory_info() -> tuple[Optional[float], Optional[float], Optional[float]]:
        if sys.platform != "win32":
            return (None, None, None)
        mem = _MEMORYSTATUSEX()
        mem.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
            return (None, None, None)
        total_gb = round(mem.ullTotalPhys / (1024**3), 1)
        avail_gb = mem.ullAvailPhys / (1024**3)
        used_gb = round(total_gb - avail_gb, 1)
        return (float(mem.dwMemoryLoad), used_gb, total_gb)

    @staticmethod
    def get_battery_info() -> tuple[Optional[int], Optional[bool]]:
        if sys.platform != "win32":
            return (None, None)
        status = _SYSTEM_POWER_STATUS()
        if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
            return (None, None)
        pct = int(status.BatteryLifePercent)
        if pct < 0 or pct > 100:
            return (None, None)
        charging = status.ACLineStatus == 1
        return (pct, charging)

    @staticmethod
    def is_online(timeout: float = 0.4) -> bool:
        try:
            with socket.create_connection(("1.1.1.1", 53), timeout=timeout):
                return True
        except OSError:
            return False

    @staticmethod
    def get_uptime_hours() -> Optional[float]:
        if sys.platform != "win32":
            return None
        ms = ctypes.windll.kernel32.GetTickCount64()
        return round(ms / 3_600_000.0, 1)

    def snapshot(self, check_network: bool = True) -> SystemSnapshot:
        drive = os.path.splitdrive(os.getcwd())[0] or "C:"
        usage = shutil.disk_usage(drive + os.sep)
        disk_free_gb = round(usage.free / (1024**3), 1)
        disk_total_gb = round(usage.total / (1024**3), 1)

        cpu = self.get_cpu_percent()
        ram_pct, ram_used, ram_total = self.get_memory_info()
        bat_pct, charging = self.get_battery_info()
        online = self.is_online() if check_network else False
        uptime = self.get_uptime_hours()

        return SystemSnapshot(
            cpu_percent=cpu,
            ram_percent=ram_pct,
            ram_used_gb=ram_used,
            ram_total_gb=ram_total,
            disk_free_gb=disk_free_gb,
            disk_total_gb=disk_total_gb,
            battery_percent=bat_pct,
            charging=charging,
            online=online,
            uptime_hours=uptime,
        )

    def format_report(self, check_network: bool = True) -> str:
        s = self.snapshot(check_network=check_network)
        parts = []
        if s.cpu_percent is not None:
            parts.append(f"CPU {s.cpu_percent}%")
        if s.ram_percent is not None:
            parts.append(f"RAM {s.ram_percent:.0f}% ({s.ram_used_gb}/{s.ram_total_gb} GB)")
        parts.append(f"Disk {s.disk_free_gb}/{s.disk_total_gb} GB free")
        if s.battery_percent is not None:
            plug = "charging" if s.charging else "on battery"
            parts.append(f"Battery {s.battery_percent}% ({plug})")
        if s.uptime_hours is not None:
            parts.append(f"Uptime {s.uptime_hours}h")
        if check_network:
            parts.append("Network online" if s.online else "Network offline")
        return "Diagnostics: " + " | ".join(parts) + "."
