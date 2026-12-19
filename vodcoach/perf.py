"""Real measurements only: wall-clock timers and peak resident memory (process + children), sampled."""
from __future__ import annotations

import os
import platform
import sys
import threading
import time

import psutil


def machine_info() -> dict:
    vm = psutil.virtual_memory()
    return {"platform": platform.platform(), "python": platform.python_version(), "cpu_count": os.cpu_count(),
            "processor": platform.processor() or platform.machine(), "ram_total_gb": round(vm.total / 2**30, 1),
            "ram_available_gb": round(vm.available / 2**30, 1), "frozen": bool(getattr(sys, "frozen", False))}


class PeakMemory:
    """Samples RSS of a process and all its children every `interval` s in a background thread."""

    def __init__(self, pid: int | None = None, interval: float = 0.05):
        self.pid = pid or os.getpid()
        self.interval = interval
        self.peak_bytes = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="peak-memory")

    def _sample(self) -> None:
        try:
            p = psutil.Process(self.pid)
            total = p.memory_info().rss
            for c in p.children(recursive=True):
                try:
                    total += c.memory_info().rss
                except psutil.Error:
                    pass
            self.peak_bytes = max(self.peak_bytes, total)
        except psutil.Error:
            pass

    def _run(self) -> None:
        while not self._stop.is_set():
            self._sample()
            self._stop.wait(self.interval)

    def start(self) -> "PeakMemory":
        self._sample()
        self._thread.start()
        return self

    def stop(self) -> float:
        self._stop.set()
        self._thread.join(timeout=2)
        return round(self.peak_bytes / 2**20, 1)


class Timer:
    def __init__(self):
        self.t0 = time.perf_counter()

    def lap(self) -> float:
        t = time.perf_counter()
        d, self.t0 = t - self.t0, t
        return round(d, 3)
