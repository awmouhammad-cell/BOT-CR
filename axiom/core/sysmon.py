"""System resource monitor (CPU, RAM, NVIDIA GPU through NVML when available)."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass

log = logging.getLogger("axiom.core.sysmon")


@dataclass
class SystemSample:
    cpu_system: float | None = None
    cpu_process: float | None = None
    ram_used_gb: float | None = None
    ram_total_gb: float | None = None
    process_ram_mb: float | None = None
    gpu_util: float | None = None
    gpu_mem_used_mb: float | None = None
    gpu_mem_total_mb: float | None = None
    gpu_name: str = ""


class SystemMonitor:
    def __init__(self) -> None:
        self.gpu_status = "non initialisé"
        self._psutil = None
        self._proc = None
        self._nvml = None
        self._gpu_handle = None
        self.gpu_name = ""

    def init(self) -> None:
        try:
            import psutil
            self._psutil = psutil
            self._proc = psutil.Process(os.getpid())
            self._proc.cpu_percent(None)
            psutil.cpu_percent(None)
        except Exception as exc:
            log.warning("psutil indisponible : CPU/RAM non mesurés (%s)", exc)
        try:
            import pynvml
            pynvml.nvmlInit()
            self._gpu_handle = pynvml.nvmlDeviceGetHandleByIndex(0)
            name = pynvml.nvmlDeviceGetName(self._gpu_handle)
            self.gpu_name = name.decode() if isinstance(name, bytes) else str(name)
            self._nvml = pynvml
            self.gpu_status = f"NVIDIA {self.gpu_name}" if "nvidia" not in self.gpu_name.lower() \
                else self.gpu_name
        except ImportError:
            self.gpu_status = "mesure GPU indisponible (nvidia-ml-py non installé)"
        except Exception as exc:
            self.gpu_status = f"aucun GPU NVIDIA détecté ({type(exc).__name__})"

    def sample(self) -> SystemSample:
        s = SystemSample(gpu_name=self.gpu_name)
        if self._psutil is not None:
            try:
                s.cpu_system = self._psutil.cpu_percent(None)
                s.cpu_process = self._proc.cpu_percent(None) / max(1, self._psutil.cpu_count() or 1)
                vm = self._psutil.virtual_memory()
                s.ram_used_gb = (vm.total - vm.available) / 1e9
                s.ram_total_gb = vm.total / 1e9
                s.process_ram_mb = self._proc.memory_info().rss / 1e6
            except Exception:
                pass
        if self._nvml is not None:
            try:
                u = self._nvml.nvmlDeviceGetUtilizationRates(self._gpu_handle)
                m = self._nvml.nvmlDeviceGetMemoryInfo(self._gpu_handle)
                s.gpu_util = float(u.gpu)
                s.gpu_mem_used_mb = m.used / 1e6
                s.gpu_mem_total_mb = m.total / 1e6
            except Exception:
                pass
        return s

    def shutdown(self) -> None:
        if self._nvml is not None:
            try:
                self._nvml.nvmlShutdown()
            except Exception:
                pass
            self._nvml = None
