"""Detect the machine's CPU / GPU and recommend how to run Howl on it.

Detection shells out to the usual tools (nvidia-smi, lspci, PowerShell) through an injectable `run`
function and parses their text with small pure functions, so every parser is unit-tested against real
output. Nothing here imports torch.
"""
from __future__ import annotations

import ctypes
import os
import platform
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

Runner = Callable[[list[str]], "str | None"]

GPU_DEVICES = ("cuda", "mps")   # devices that count as "the GPU" in messages
MIN_NVIDIA_DRIVER = 525   # CUDA 12.x wheels need a driver at least this new


@dataclass
class Gpu:
    name: str
    vendor: str                       # nvidia | amd | intel | apple | other
    vram_gb: float | None = None
    driver: str | None = None
    compute_cap: float | None = None  # NVIDIA only (e.g. 8.6 for an RTX 3080)
    cores: int | None = None          # Apple only: GPU core count


@dataclass
class Hardware:
    os: str                           # linux | windows | macos
    arch: str
    cpu: str
    cores: int                        # logical cores
    ram_gb: float | None
    gpus: list[Gpu] = field(default_factory=list)

    @property
    def apple_gpu(self) -> Gpu | None:
        return next((g for g in self.gpus if g.vendor == "apple"), None)

    @property
    def nvidia(self) -> Gpu | None:
        return max((g for g in self.gpus if g.vendor == "nvidia"), key=lambda g: g.vram_gb or 0, default=None)


@dataclass
class Recommendation:
    device: str                       # cuda | mps | cpu
    compute_type: str                 # float16 | int8_float16 | int8
    model: str                        # Whisper model
    torch_extra: str                  # which torch build to install: cu124 | cpu
    notes: list[str] = field(default_factory=list)
    expect: str = ""
    backend_extra: str = ""           # extra install group for the Whisper backend ("apple" = MLX), if any


# ---- running commands -----------------------------------------------------------------

def run(cmd: list[str]) -> str | None:
    """Run a command and return its stdout, or None if it's missing, fails or hangs."""
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=15, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


# ---- parsers (pure) --------------------------------------------------------------------

def parse_nvidia_smi(text: str) -> list[Gpu]:
    """`nvidia-smi --query-gpu=name,memory.total,driver_version[,compute_cap] --format=csv,noheader,nounits`."""
    gpus = []
    for line in text.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 3 or not parts[0]:
            continue
        try:
            vram = float(parts[1]) / 1024
        except ValueError:
            vram = None
        try:
            cap = float(parts[3]) if len(parts) > 3 else None
        except ValueError:
            cap = None
        gpus.append(Gpu(parts[0], "nvidia", vram, parts[2], cap))
    return gpus


def vendor_of(name: str) -> str:
    n = name.lower()
    for word, vendor in (("nvidia", "nvidia"), ("geforce", "nvidia"), ("quadro", "nvidia"), ("rtx", "nvidia"),
                         ("radeon", "amd"), ("advanced micro devices", "amd"), ("amd", "amd"),
                         ("intel", "intel"), ("apple", "apple")):
        if word in n:
            return vendor
    return "other"


def parse_lspci(text: str) -> list[Gpu]:
    """Display controllers from plain `lspci` output."""
    gpus = []
    for line in text.splitlines():
        m = re.search(r"(?:VGA compatible controller|3D controller|Display controller):\s*(.+?)(?:\s*\(rev [0-9a-f]+\))?$", line)
        if m:
            name = re.sub(r"\s+", " ", m.group(1)).strip()
            gpus.append(Gpu(name, vendor_of(name)))
    return gpus


def parse_windows_video(text: str) -> list[Gpu]:
    """One adapter name per line, from `Get-CimInstance Win32_VideoController`."""
    return [Gpu(n.strip(), vendor_of(n)) for n in text.splitlines() if n.strip() and n.strip().lower() != "name"]


def parse_apple_gpu(text: str, fallback_name: str = "Apple Silicon GPU") -> Gpu:
    """The Apple GPU from `system_profiler SPDisplaysDataType` (name and core count; both optional)."""
    name = re.search(r"Chipset Model:\s*(.+)", text)
    cores = re.search(r"Total Number of Cores:\s*(\d+)", text)
    return Gpu(name.group(1).strip() if name else fallback_name, "apple", cores=int(cores.group(1)) if cores else None)


def parse_meminfo(text: str) -> float | None:
    m = re.search(r"^MemTotal:\s+(\d+)\s*kB", text, re.M)
    return int(m.group(1)) / 1024 / 1024 if m else None


def parse_cpuinfo(text: str) -> str | None:
    m = re.search(r"^model name\s*:\s*(.+)$", text, re.M)
    return re.sub(r"\s+", " ", m.group(1)).strip() if m else None


# ---- detection -------------------------------------------------------------------------

class _MemStatus(ctypes.Structure):
    _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong), ("sullAvailExtendedVirtual", ctypes.c_ulonglong)]


def _windows_ram_gb() -> float | None:
    try:
        status = _MemStatus()
        status.dwLength = ctypes.sizeof(_MemStatus)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))  # type: ignore[attr-defined]
        return status.ullTotalPhys / 1024 ** 3
    except (AttributeError, OSError):
        return None


def _powershell(command: str, runner: Runner) -> str | None:
    return runner(["powershell", "-NoProfile", "-NonInteractive", "-Command", command])


def detect(runner: Runner = run, system: str | None = None) -> Hardware:
    system = (system or platform.system()).lower()
    os_name = {"linux": "linux", "windows": "windows", "darwin": "macos"}.get(system, system)
    arch = platform.machine().lower()
    cores = os.cpu_count() or 1
    cpu, ram, gpus = platform.processor() or "unknown CPU", None, []

    if os_name == "linux":
        cpu = parse_cpuinfo(Path("/proc/cpuinfo").read_text()) or cpu if Path("/proc/cpuinfo").exists() else cpu
        ram = parse_meminfo(Path("/proc/meminfo").read_text()) if Path("/proc/meminfo").exists() else None
        gpus = parse_lspci(runner(["lspci"]) or "")
    elif os_name == "windows":
        cpu = (_powershell("(Get-CimInstance Win32_Processor).Name", runner) or cpu).strip() or cpu
        ram = _windows_ram_gb()
        gpus = parse_windows_video(_powershell("(Get-CimInstance Win32_VideoController).Name", runner) or "")
    elif os_name == "macos":
        cpu = (runner(["sysctl", "-n", "machdep.cpu.brand_string"]) or cpu).strip()
        mem = runner(["sysctl", "-n", "hw.memsize"])
        ram = int(mem) / 1024 ** 3 if mem and mem.strip().isdigit() else None
        if arch == "arm64":
            gpus = [parse_apple_gpu(runner(["system_profiler", "SPDisplaysDataType"]) or "", cpu or "Apple Silicon GPU")]

    # nvidia-smi knows the real VRAM / driver / compute capability, and works the same on Linux and Windows
    smi = runner(["nvidia-smi", "--query-gpu=name,memory.total,driver_version,compute_cap", "--format=csv,noheader,nounits"]) \
        or runner(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader,nounits"])
    nvidia = parse_nvidia_smi(smi or "")
    if nvidia:
        gpus = [g for g in gpus if g.vendor != "nvidia"] + nvidia   # replace lspci's nameless entries with the detailed ones
    return Hardware(os_name, arch, cpu, cores, ram, gpus)


# ---- recommendation --------------------------------------------------------------------

def _driver_major(driver: str | None) -> int | None:
    m = re.match(r"(\d+)", driver or "")
    return int(m.group(1)) if m else None


def recommend(hw: Hardware) -> Recommendation:
    """Pick a device, Whisper model and torch build for this hardware."""
    notes: list[str] = []
    gpu = hw.nvidia
    if gpu and hw.os in ("linux", "windows"):
        major = _driver_major(gpu.driver)
        if major is not None and major < MIN_NVIDIA_DRIVER:
            notes.append(f"{gpu.name} found, but its driver ({gpu.driver}) is older than {MIN_NVIDIA_DRIVER}, which the "
                         f"GPU build of PyTorch needs. Update the NVIDIA driver and re-run setup to use the GPU; "
                         f"running on the CPU for now.")
        elif gpu.compute_cap is not None and gpu.compute_cap < 5.0:
            notes.append(f"{gpu.name} (compute capability {gpu.compute_cap}) is too old for current PyTorch GPU builds; using the CPU.")
        else:
            vram = gpu.vram_gb
            # float16 needs tensor-core era GPUs (Volta, cc 7.0+); older cards run int8
            fp16 = gpu.compute_cap is None or gpu.compute_cap >= 7.0
            if vram is not None and vram >= 8:
                model, ctype = "large-v3", "float16" if fp16 else "int8"
            elif vram is not None and vram >= 5:
                model, ctype = "large-v3", "int8_float16" if fp16 else "int8"
            elif vram is not None and vram >= 3:
                model, ctype = "medium", "int8_float16" if fp16 else "int8"
            else:
                model, ctype = "small", "int8_float16" if fp16 else "int8"
                notes.append("Could not read the GPU's memory, so choosing a conservative model.")
            vram_txt = f"{vram:.0f} GB" if vram else "unknown memory"
            notes.append(f"Using {gpu.name} ({vram_txt}): the most accurate Whisper model that fits comfortably.")
            if len([g for g in hw.gpus if g.vendor == "nvidia"]) > 1:
                notes.append("Several NVIDIA GPUs found; the one with the most memory is used.")
            return Recommendation("cuda", ctype, model, "cu124", notes,
                                  "Typically several times faster than real time on a GPU like this (not measured on this machine).")
    elif hw.os == "macos" and hw.arch == "arm64" and hw.apple_gpu:
        return _recommend_apple(hw, notes)
    elif hw.os == "macos":
        notes.append("macOS without Apple Silicon: faster-whisper has no GPU backend here, so transcription runs on the CPU.")
    elif any(g.vendor == "amd" for g in hw.gpus):
        notes.append("An AMD GPU was found. PyTorch's GPU builds for AMD aren't supported by this setup, so the CPU is used.")

    # CPU-only: pick by cores and memory
    if hw.cores >= 6 and (hw.ram_gb is None or hw.ram_gb >= 8):
        model = "small"
    elif hw.cores >= 4 and (hw.ram_gb is None or hw.ram_gb >= 6):
        model = "base"
    else:
        model = "tiny"
        notes.append("This machine is short on cores or memory; the small 'tiny' model keeps it usable but is less accurate.")
    notes.append(f"CPU only ({hw.cores} threads" + (f", {hw.ram_gb:.0f} GB RAM" if hw.ram_gb else "") + f"): '{model}' balances accuracy and speed.")
    return Recommendation("cpu", "int8", model, "cpu", notes,
                          "Roughly real time or slower (an 18-minute recording took about 21 minutes on a 12-thread laptop CPU).")


def _recommend_apple(hw: Hardware, notes: list[str]) -> Recommendation:
    """Apple Silicon: MLX runs Whisper on the GPU (unified memory, so RAM decides the model) and PyTorch's Metal
    (mps) backend runs the speaker-detection models. Both come from the plain CPU torch wheel plus the `apple` extra."""
    gpu = hw.apple_gpu
    ram = hw.ram_gb
    if ram is None or ram >= 16:
        model = "large-v3-turbo"
    elif ram >= 8:
        model = "small"
    else:
        model = "base"
    cores = f", {gpu.cores} GPU cores" if gpu.cores else ""
    notes.append(f"Using the Apple GPU ({gpu.name}{cores}) through MLX (Whisper) and Metal (speaker detection).")
    if ram is not None:
        notes.append(f"Unified memory is {ram:.0f} GB; '{model}' is the most accurate model that fits comfortably.")
    return Recommendation("mps", "float16", model, "cpu", notes,
                          "Typically several times faster than real time (not measured on this machine).", backend_extra="apple")


def describe(hw: Hardware) -> list[str]:
    lines = [f"OS: {hw.os} ({hw.arch})", f"CPU: {hw.cpu} ({hw.cores} threads)",
             f"RAM: {hw.ram_gb:.0f} GB" if hw.ram_gb else "RAM: unknown"]
    for g in hw.gpus:
        extra = [f"{g.vram_gb:.0f} GB" if g.vram_gb else "", f"driver {g.driver}" if g.driver else "",
                 f"compute {g.compute_cap}" if g.compute_cap else "",
                 f"{g.cores} cores" if g.cores else ""]
        lines.append(f"GPU: {g.name}" + (f" ({', '.join(e for e in extra if e)})" if any(extra) else ""))
    if not hw.gpus:
        lines.append("GPU: none detected")
    return lines
