"""Lightweight cross-platform CPU, memory, and disk telemetry without external stacks."""

import ctypes
import os
from pathlib import Path
import shutil
import sys
import threading

from app.schemas import SystemTelemetry


class _MemoryStatusEx(ctypes.Structure):
    """Win32 MEMORYSTATUSEX structure for reading host RAM usage."""

    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


class TelemetryCollector:
    """Collects lightweight OS and process metrics on Linux containers and Windows."""

    def __init__(self, storage_path: Path) -> None:
        self._storage_path = storage_path
        self._lock = threading.Lock()
        self._prev_cpu_idle: int | None = None
        self._prev_cpu_total: int | None = None

    def _read_linux_cpu_percent(self) -> float | None:
        """Compute CPU usage percentage from /proc/stat deltas."""
        proc_stat = Path("/proc/stat")
        if not proc_stat.is_file():
            return None
        try:
            first_line = proc_stat.read_text(encoding="utf-8").splitlines()[0]
            parts = first_line.split()
            if parts[0] != "cpu":
                return None
            values = [int(v) for v in parts[1:]]
            idle = values[3] + (values[4] if len(values) > 4 else 0)
            total = sum(values)

            with self._lock:
                if self._prev_cpu_idle is None or self._prev_cpu_total is None:
                    self._prev_cpu_idle = idle
                    self._prev_cpu_total = total
                    return None
                delta_total = total - self._prev_cpu_total
                delta_idle = idle - self._prev_cpu_idle
                self._prev_cpu_idle = idle
                self._prev_cpu_total = total

            if delta_total <= 0:
                return 0.0
            return round(((delta_total - delta_idle) / delta_total) * 100.0, 1)
        except Exception:
            return None

    @staticmethod
    def _read_linux_memory() -> tuple[float | None, float | None, float | None, float | None]:
        """Read system RAM and process RSS memory from /proc on Linux."""
        total_mb = used_mb = pct = rss_mb = None
        meminfo = Path("/proc/meminfo")
        if meminfo.is_file():
            try:
                kv: dict[str, int] = {}
                for line in meminfo.read_text(encoding="utf-8").splitlines():
                    if ":" not in line:
                        continue
                    key, raw_val = line.split(":", 1)
                    num = int(raw_val.strip().split()[0])
                    kv[key] = num
                if "MemTotal" in kv and ("MemAvailable" in kv or "MemFree" in kv):
                    total_kb = kv["MemTotal"]
                    avail_kb = kv.get("MemAvailable", kv.get("MemFree", 0))
                    used_kb = max(0, total_kb - avail_kb)
                    total_mb = round(total_kb / 1024.0, 1)
                    used_mb = round(used_kb / 1024.0, 1)
                    pct = round((used_kb / total_kb) * 100.0, 1) if total_kb > 0 else 0.0
            except Exception:
                pass

        proc_status = Path("/proc/self/status")
        if proc_status.is_file():
            try:
                for line in proc_status.read_text(encoding="utf-8").splitlines():
                    if line.startswith("VmRSS:"):
                        rss_kb = int(line.split(":")[1].strip().split()[0])
                        rss_mb = round(rss_kb / 1024.0, 1)
                        break
            except Exception:
                pass

        return total_mb, used_mb, pct, rss_mb

    @staticmethod
    def _read_windows_memory() -> tuple[float | None, float | None, float | None]:
        """Read host RAM usage via GlobalMemoryStatusEx on Windows."""
        if sys.platform != "win32" or not hasattr(ctypes, "windll"):
            return None, None, None
        try:
            mem = _MemoryStatusEx()
            mem.dwLength = ctypes.sizeof(_MemoryStatusEx)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
                total_mb = round(mem.ullTotalPhys / (1024.0 * 1024.0), 1)
                avail_mb = mem.ullAvailPhys / (1024.0 * 1024.0)
                used_mb = round(max(0.0, total_mb - avail_mb), 1)
                pct = round(float(mem.dwMemoryLoad), 1)
                return total_mb, used_mb, pct
        except Exception:
            pass
        return None, None, None

    def collect(self) -> SystemTelemetry:
        """Gather a snapshot of CPU, memory, and disk metrics."""
        cpu_cores = os.cpu_count() or 1
        load_1m: float | None = None
        if hasattr(os, "getloadavg"):
            try:
                load_1m = round(os.getloadavg()[0], 2)
            except OSError:
                load_1m = None

        cpu_percent = self._read_linux_cpu_percent()
        if sys.platform == "win32":
            mem_total, mem_used, mem_pct = self._read_windows_memory()
            rss_mb = None
        else:
            mem_total, mem_used, mem_pct, rss_mb = self._read_linux_memory()

        target = self._storage_path if self._storage_path.exists() else self._storage_path.parent
        usage = shutil.disk_usage(target)
        gb = 1024.0 ** 3
        disk_total = round(usage.total / gb, 2)
        disk_used = round(usage.used / gb, 2)
        disk_free = round(usage.free / gb, 2)
        disk_pct = round((usage.used / usage.total) * 100.0, 1) if usage.total > 0 else 0.0

        return SystemTelemetry(
            cpu_cores=cpu_cores,
            cpu_usage_percent=cpu_percent,
            load_average_1m=load_1m,
            memory_total_mb=mem_total,
            memory_used_mb=mem_used,
            memory_usage_percent=mem_pct,
            process_rss_mb=rss_mb,
            disk_total_gb=disk_total,
            disk_used_gb=disk_used,
            disk_free_gb=disk_free,
            disk_usage_percent=disk_pct,
        )
