"""Hardware detection parsers and the recommendation rules, against real command output formats."""
import pytest

from howl.hardware import (Gpu, Hardware, detect, describe, parse_apple_gpu, parse_cpuinfo, parse_lspci, parse_meminfo,
                           parse_nvidia_smi, parse_windows_video, recommend, vendor_of)

SMI_3080 = "NVIDIA GeForce RTX 3080, 10240, 551.86, 8.6\n"
LSPCI = """00:00.0 Host bridge: Advanced Micro Devices, Inc. [AMD] Device 14e8
c4:00.0 VGA compatible controller: Advanced Micro Devices, Inc. [AMD/ATI] HawkPoint2 (rev c8)
c4:00.1 Audio device: Advanced Micro Devices, Inc. [AMD/ATI] Rembrandt Radeon High Definition Audio Controller
01:00.0 3D controller: NVIDIA Corporation GA104 [GeForce RTX 3070 Mobile] (rev a1)
"""
MEMINFO = "MemTotal:       15016532 kB\nMemFree:         702000 kB\n"
CPUINFO = "processor\t: 0\nmodel name\t: AMD Ryzen 5   220 w/ Radeon 740M Graphics\nflags\t: fpu\n"


def hw(cores=12, ram=16.0, gpus=(), os="linux", arch="x86_64"):
    return Hardware(os, arch, "Test CPU", cores, ram, list(gpus))


def nv(name, vram, driver="551.86", cap=8.6):
    return Gpu(name, "nvidia", vram, driver, cap)


# ---- parsers ---------------------------------------------------------------------------

def test_nvidia_smi_parsing_with_and_without_compute_cap():
    g, = parse_nvidia_smi(SMI_3080)
    assert (g.name, g.vendor, round(g.vram_gb, 1), g.driver, g.compute_cap) == ("NVIDIA GeForce RTX 3080", "nvidia", 10.0, "551.86", 8.6)
    g, = parse_nvidia_smi("Quadro P2000, 5120, 472.12\n")                      # older nvidia-smi: no compute_cap column
    assert g.compute_cap is None and round(g.vram_gb) == 5
    two = parse_nvidia_smi("NVIDIA A, 8192, 535.1, 8.0\nNVIDIA B, 24576, 535.1, 8.9\n")
    assert [g.name for g in two] == ["NVIDIA A", "NVIDIA B"]
    assert parse_nvidia_smi("") == [] and parse_nvidia_smi("garbage\n") == []
    assert parse_nvidia_smi("RTX, [N/A], 551.86, 8.6")[0].vram_gb is None       # laptops sometimes report N/A


def test_lspci_keeps_only_display_controllers():
    gpus = parse_lspci(LSPCI)
    assert [(g.vendor, g.name) for g in gpus] == [("amd", "Advanced Micro Devices, Inc. [AMD/ATI] HawkPoint2"),
                                                  ("nvidia", "NVIDIA Corporation GA104 [GeForce RTX 3070 Mobile]")]


def test_windows_video_controller_names():
    gpus = parse_windows_video("NVIDIA GeForce RTX 3080\r\nMicrosoft Basic Display Adapter\r\nIntel(R) UHD Graphics 770\r\n")
    assert [g.vendor for g in gpus] == ["nvidia", "other", "intel"]


def test_vendor_guesses():
    assert [vendor_of(n) for n in ("GeForce GTX 1060", "Radeon RX 6800", "Intel Arc A770", "Apple M2", "VMware SVGA")] == \
        ["nvidia", "amd", "intel", "apple", "other"]


def test_meminfo_and_cpuinfo():
    assert round(parse_meminfo(MEMINFO), 1) == 14.3 and parse_meminfo("nothing") is None
    assert parse_cpuinfo(CPUINFO) == "AMD Ryzen 5 220 w/ Radeon 740M Graphics" and parse_cpuinfo("") is None


# ---- detect() with a fake runner ---------------------------------------------------------

def test_detect_windows_with_a_3080():
    def runner(cmd):
        if cmd[0] == "nvidia-smi":
            return SMI_3080 if "compute_cap" in cmd[1] else None
        if cmd[0] == "powershell":
            return {"Processor": "AMD Ryzen 7 5800X 8-Core Processor\r\n", "VideoController": "NVIDIA GeForce RTX 3080\r\n"}[
                "Processor" if "Processor" in cmd[-1] else "VideoController"]
        return None
    h = detect(runner, system="Windows")
    assert h.os == "windows" and h.cpu == "AMD Ryzen 7 5800X 8-Core Processor"
    assert [(g.name, g.vendor) for g in h.gpus] == [("NVIDIA GeForce RTX 3080", "nvidia")]    # nvidia-smi entry replaces the generic one
    assert h.nvidia.vram_gb == pytest.approx(10.0)


def test_detect_survives_every_tool_being_missing():
    h = detect(lambda cmd: None, system="Windows")
    assert h.gpus == [] and h.cores >= 1
    assert detect(lambda cmd: None, system="Linux").os == "linux"


def test_detect_falls_back_to_the_smi_query_without_compute_cap():
    calls = []

    def runner(cmd):
        calls.append(cmd)
        if cmd[0] == "nvidia-smi":
            return None if "compute_cap" in cmd[1] else "Quadro P2000, 5120, 472.12\n"
        return None
    assert detect(runner, system="Linux").nvidia.name == "Quadro P2000" and len([c for c in calls if c[0] == "nvidia-smi"]) == 2


# ---- recommendations -----------------------------------------------------------------------

def test_rtx_3080_on_windows_gets_the_big_model_on_the_gpu():
    r = recommend(hw(gpus=[nv("NVIDIA GeForce RTX 3080", 10.0)], os="windows"))
    assert (r.device, r.model, r.compute_type, r.torch_extra) == ("cuda", "large-v3", "float16", "cu124")
    assert any("RTX 3080" in n for n in r.notes) and "not measured" in r.expect


@pytest.mark.parametrize("vram, cap, expect", [
    (24.0, 8.9, ("large-v3", "float16")),
    (8.0, 8.6, ("large-v3", "float16")),
    (6.0, 7.5, ("large-v3", "int8_float16")),
    (6.0, 6.1, ("large-v3", "int8")),            # Pascal: no fast float16, so plain int8
    (4.0, 7.5, ("medium", "int8_float16")),
    (2.0, 7.5, ("small", "int8_float16")),
])
def test_model_follows_gpu_memory_and_generation(vram, cap, expect):
    r = recommend(hw(gpus=[nv("GPU", vram, cap=cap)]))
    assert r.device == "cuda" and (r.model, r.compute_type) == expect


def test_unreadable_vram_is_conservative_and_says_so():
    r = recommend(hw(gpus=[nv("GPU", None)]))
    assert (r.device, r.model) == ("cuda", "small") and any("conservative" in n for n in r.notes)


def test_old_driver_or_ancient_gpu_falls_back_to_cpu_with_an_explanation():
    r = recommend(hw(gpus=[nv("NVIDIA GeForce GTX 970", 4.0, driver="470.82")], os="windows"))
    assert r.device == "cpu" and r.torch_extra == "cpu" and "driver" in r.notes[0] and "525" in r.notes[0]
    r = recommend(hw(gpus=[nv("Old Card", 2.0, cap=3.0)]))
    assert r.device == "cpu" and "too old" in r.notes[0]


SYSTEM_PROFILER = """Graphics/Displays:

    Apple M1 Pro:

      Chipset Model: Apple M1 Pro
      Type: GPU
      Bus: Built-In
      Total Number of Cores: 14
      Vendor: Apple (0x106b)
      Metal Support: Metal 4
"""


def test_apple_gpu_parsing():
    g = parse_apple_gpu(SYSTEM_PROFILER)
    assert (g.name, g.vendor, g.cores) == ("Apple M1 Pro", "apple", 14)
    g = parse_apple_gpu("", "Apple M9")                                       # system_profiler missing or empty
    assert (g.name, g.cores) == ("Apple M9", None)


def test_detect_on_apple_silicon_reads_gpu_cores(monkeypatch):
    monkeypatch.setattr("platform.machine", lambda: "arm64")

    def runner(cmd):
        return {"sysctl -n machdep.cpu.brand_string": "Apple M1 Pro\n", "sysctl -n hw.memsize": str(16 * 1024 ** 3),
                "system_profiler SPDisplaysDataType": SYSTEM_PROFILER}.get(" ".join(cmd))
    h = detect(runner, system="Darwin")
    assert (h.os, h.arch, round(h.ram_gb)) == ("macos", "arm64", 16)
    assert [(g.vendor, g.name, g.cores) for g in h.gpus] == [("apple", "Apple M1 Pro", 14)]
    assert any("14 cores" in line for line in describe(h))


def test_amd_gpu_uses_the_cpu_and_explains():
    r = recommend(hw(gpus=[Gpu("Radeon RX 6800", "amd")], os="windows"))
    assert r.device == "cpu" and any("AMD" in n for n in r.notes)


@pytest.mark.parametrize("ram, model", [(32.0, "large-v3-turbo"), (16.0, "large-v3-turbo"), (8.0, "small"), (4.0, "base"), (None, "large-v3-turbo")])
def test_apple_silicon_uses_the_gpu_and_picks_a_model_by_memory(ram, model):
    r = recommend(hw(ram=ram, gpus=[Gpu("Apple M2", "apple", cores=10)], os="macos", arch="arm64"))
    assert (r.device, r.model, r.torch_extra, r.backend_extra) == ("mps", model, "cpu", "apple")
    assert any("Apple GPU" in n and "10 GPU cores" in n for n in r.notes)


def test_intel_mac_has_no_gpu_path():
    r = recommend(hw(gpus=[], os="macos", arch="x86_64"))
    assert r.device == "cpu" and r.backend_extra == "" and any("Apple Silicon" in n for n in r.notes)


def test_nvidia_on_macos_is_ignored_and_multiple_gpus_pick_the_biggest():
    assert recommend(hw(gpus=[nv("GPU", 10.0)], os="macos")).device == "cpu"
    r = recommend(hw(gpus=[nv("Small", 4.0), nv("Big", 24.0)]))
    assert r.model == "large-v3" and any("Several NVIDIA" in n for n in r.notes)


@pytest.mark.parametrize("cores, ram, model", [(12, 14.0, "small"), (8, 16.0, "small"), (6, 8.0, "small"), (6, 4.0, "tiny"), (6, 6.0, "base"),
                                               (4, 8.0, "base"), (2, 8.0, "tiny"), (16, None, "small")])
def test_cpu_model_follows_cores_and_memory(cores, ram, model):
    r = recommend(hw(cores=cores, ram=ram))
    assert (r.device, r.compute_type, r.torch_extra, r.model) == ("cpu", "int8", "cpu", model)


def test_describe_lists_everything_useful():
    lines = describe(hw(gpus=[nv("NVIDIA GeForce RTX 3080", 10.0)], os="windows"))
    assert lines[0] == "OS: windows (x86_64)" and "RAM: 16 GB" in lines
    assert any(l.startswith("GPU: NVIDIA GeForce RTX 3080 (10 GB, driver 551.86, compute 8.6)") for l in lines)
    assert describe(hw())[-1] == "GPU: none detected"
