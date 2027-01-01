"""Looks at this computer and says in plain words what of instant works on it, what will be slower, and what repairs that. It ends with a made-up clip that is stitched here. It installs nothing."""
import contextlib
import functools
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
from pathlib import Path

import numpy as np

from . import chip, finder, native, programs, sdknet, soundclean, synthetic, system

GOOD, SLOW, BAD, NOTE = "ok", "slower", "MISSING", "-"
MAKERS = {"0x8086": "Intel", "0x1002": "AMD", "0x10de": "NVIDIA"}
PLACES = {"red": .5, "green": .5, "blue": .5, "magenta": .5, "white": .5}                  # marks of the made-up clip and how many degrees they may be off
NAMES = {"apt": "Ubuntu", "dnf": "Fedora", "pacman": "Arch"}
DRIVERS = {"Intel": {"apt": "intel-opencl-icd", "dnf": "intel-compute-runtime", "pacman": "intel-compute-runtime"}, "AMD": {"apt": "mesa-opencl-icd", "dnf": "mesa-libOpenCL", "pacman": "opencl-mesa"},
           "NVIDIA": {"apt": "ubuntu-drivers-common && sudo ubuntu-drivers install", "dnf": "akmod-nvidia xorg-x11-drv-nvidia-cuda", "pacman": "opencl-nvidia"}, None: {"apt": "pocl-opencl-icd", "dnf": "pocl", "pacman": "pocl"}}
PAGES = {"Intel": "https://www.intel.com/content/www/us/en/support/detect.html", "AMD": "https://www.amd.com/en/support/download/drivers.html", "NVIDIA": "https://www.nvidia.com/en-us/drivers/"}


@functools.cache
def _manager():
    return next((m for m in NAMES if shutil.which(m)), None)


def install(packages):
    """The one command for this Linux, or for the three where we do not know it. packages: by package manager"""
    how = {"apt": "sudo apt install", "dnf": "sudo dnf install", "pacman": "sudo pacman -S"}
    if m := _manager():
        return f"{how[m]} {packages[m]}"
    return " / ".join(f"{NAMES[m]}: {how[m]} {p}" for m, p in packages.items())


def makers():
    """Who made the graphics chips, and their names where the system knows them"""
    out = {}
    if system.WINDOWS:
        import winreg
        root = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
        for i in range(20):
            with contextlib.suppress(OSError), winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"{root}\{i:04d}") as k:
                name = winreg.QueryValueEx(k, "DriverDesc")[0]
                out[next((m for m in ("Intel", "NVIDIA", "AMD") if m.lower() in name.lower() or m == "AMD" and "radeon" in name.lower()), name)] = name
    else:
        for f in sorted(Path("/sys/class/drm").glob("card[0-9]*/device/vendor")):
            with contextlib.suppress(OSError):
                m = MAKERS.get(f.read_text().strip())
                out.setdefault(m or "another maker", f"a chip by {m}" if m else "a chip we do not know")
    return out


def computer():
    name = platform.processor()
    if system.WINDOWS:
        import winreg
        with contextlib.suppress(OSError), winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            name = winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
        where = f"Windows {platform.release()}, version {platform.version()}"
    else:
        with contextlib.suppress(OSError, StopIteration), open("/proc/cpuinfo") as f:
            name = next(l for l in f if l.startswith("model name")).split(":")[1].strip()
        with contextlib.suppress(OSError):
            where = platform.freedesktop_os_release().get("PRETTY_NAME", "Linux")
    if platform.machine().lower() not in ("x86_64", "amd64"):
        yield BAD, "processor", f"{name}, {platform.machine()}. instant was only ever run on 64-bit processors by Intel or AMD", None
    else:
        yield GOOD, "processor", f"{name}, {os.cpu_count()} threads. {where}", None


def graphics():
    chips = makers()
    try:
        import pyopencl as cl
        found = chip.devices(cl)
    except (ImportError, chip.Lacks) as e:
        yield BAD, "graphics chip", str(e), None
        return
    for n, d in enumerate(found):
        real, most = d.type & cl.device_type.GPU, min(d.image2d_max_width, d.image2d_max_height)
        said = f"{d.name.strip()}, driver {d.driver_version}" + ("" if real else "; that is the processor, which draws the same pictures far slower") + ("" if n else ": instant uses this one")
        if most < 7680:
            said += f". Its pictures end at {most} pixels, so larger videos cannot be made"
        yield (GOOD if real else SLOW) if not n else NOTE, "graphics chip" if real else "OpenCL", said, None
    if any(d.type & cl.device_type.GPU for d in found):
        return
    seen = ", ".join(chips.values()) or "none that the system knows"
    if "Microsoft Basic" in seen:
        seen += ", which is what Windows shows as long as the real chip has no driver"
    fix = next(((PAGES if system.WINDOWS else {m: install(DRIVERS[m]) for m in PAGES})[m] for m in PAGES if m in chips), None)
    if system.WINDOWS and fix:
        fix = f"get the newest driver from its maker: {fix}"
    if found:
        yield SLOW, "graphics driver", f"the graphics chip ({seen}) has no OpenCL driver", fix
    elif system.WINDOWS and "OCL_ICD_FILENAMES" in os.environ and system.administrator():
        yield BAD, "graphics driver", "the driver for the processor is here, but Windows keeps it from programs that run as administrator", "start instant as usual, without Run as administrator"
    else:
        yield BAD, "graphics driver", f"nothing here can draw the pictures: no OpenCL driver was found. Graphics chip: {seen}", fix or by_processor()
        if fix:
            yield NOTE, "or", "without a graphics chip the processor can draw, far slower", by_processor()


def by_processor():
    return "uv sync --no-dev --extra processor" if system.WINDOWS else install(DRIVERS[None])


def films():
    fix = {"apt": "ffmpeg", "dnf": "https://mirrors.rpmfusion.org/free/fedora/rpmfusion-free-release-$(rpm -E %fedora).noarch.rpm && sudo dnf swap ffmpeg-free ffmpeg --allowerasing", "pacman": "ffmpeg"}
    get = "uv sync --no-dev" if system.WINDOWS else install(fix)
    try:
        ask = lambda *a: subprocess.run(["ffmpeg", "-hide_banner", "-v", "error", *a], capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout
        version, encoders = ask("-version").split("\n")[0], ask("-encoders")
    except OSError:
        yield BAD, "ffmpeg", "is not there. It reads and writes the videos", get
        return
    name = re.sub(r" Copyright.*", "", version)
    for codec, what in (("libx264", "ordinary videos (H.264) cannot be written"), ("libx265", "videos with 10 bits (H.265) cannot be written: X5 and X6 clips need them, unless you say --plain")):
        if codec not in encoders:
            yield BAD if codec == "libx264" else SLOW, "ffmpeg", f"{name} lacks {codec}: {what}", get
            break
    else:
        yield GOOD, "ffmpeg", name, None
    if not system.WINDOWS and "program_opencl" not in ask("-filters"):
        yield NOTE, "ffmpeg", "lacks program_opencl, so there is no second way to stitch if the first fails", get


def chip_video():
    """Decoding and encoding in the graphics chip"""
    if system.WINDOWS:
        yield NOTE, "video in the chip", "on Windows the processor decodes and encodes; --fast only takes less care", None
        return
    from . import decoder, export
    if not export.DEVICE.exists():
        yield SLOW, "video in the chip", f"there is no {export.DEVICE}, so the processor decodes and encodes", None
        return
    try:
        decoder.display()
        yield GOOD, "video in the chip", "it can be reached, so instant tries to decode there; the processor takes over where it fails", None
    except (decoder.Lacks, OSError) as e:
        driver = {"apt": "intel-media-va-driver mesa-va-drivers", "dnf": "libva-intel-media-driver mesa-va-drivers", "pacman": "intel-media-driver libva-mesa-driver"}
        yield SLOW, "video in the chip", f"instant's own quick way is not possible ({e}); ffmpeg or the processor decodes", install(driver if "VAAPI" in str(e) else {"apt": "gcc pkg-config libavformat-dev", "dnf": "gcc pkgconf ffmpeg-devel", "pacman": "base-devel ffmpeg"})


def calculations():
    names = "search", "seam", "maps", "gyro"
    lacks = [n for n in names if not native.library(n)]
    how = {4: "with AVX-512", 3: "with AVX2", 1: "for any processor"}
    if not lacks:
        yield GOOD, "calculations", f"made for this processor, {how[native.level()]}" if system.WINDOWS else "compiled for this processor", None
    else:
        yield SLOW, "calculations", "the quick ones in C are not there; the same numbers come more slowly", "use the package that was made for Windows, not the project's folder" if system.WINDOWS else install({"apt": "gcc", "dnf": "gcc", "pacman": "gcc"})


def extras():
    why = finder.missing()
    if why:
        yield NOTE, "finding people", "not set up; everything else works without", "double-click \"Set up finding people\"" if system.WINDOWS else "uv sync --no-dev --extra track, then uv run --no-sync tools/track/models.py" if "OpenVINO" in why else "uv run --no-sync tools/track/models.py"
    else:
        yield GOOD, "finding people", "the networks are there", None
    if why := soundclean.missing():
        yield NOTE, "cleaning the sound", "not set up; everything else works without", why.split("once: ")[1]
    else:
        yield GOOD, "cleaning the sound", "the network is there", None
    try:
        sdknet.folder()
        yield GOOD, "Insta360's SDK", "found", None
    except ValueError:
        yield NOTE, "Insta360's SDK", "not here" + (", and it would not run on Windows" if system.WINDOWS else "") + ". Only the options that begin with sdk, denoise for photos from ISO 400 on and recognising a dive case need it", None


def room():
    free = shutil.disk_usage(Path.home()).free / 1e9
    yield GOOD if free > 10 else SLOW, "free disk", f"{free:.0f} GB" + ("" if free > 10 else ": a minute of video takes about 1 GB, and previews up to 2 GB"), None


def _instant(folder, *a, device=None, limit=600):
    """Runs one command as a person would: (seconds, what went wrong or None)"""
    env = {**os.environ, **({"INSTANT_DEVICE": device} if device else {})}
    begun = time.monotonic()
    try:
        p = subprocess.run([sys.executable, "-m", "instant", *map(str, a)], capture_output=True, text=True, errors="replace", timeout=limit, env=env, cwd=folder, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return limit, f"it was not done after {limit} s"
    said = p.stderr.strip().split("\n")[-1][-300:]
    return time.monotonic() - begun, None if p.returncode == 0 else said or f"it ended with the number {p.returncode}, which hints at a fault of the graphics driver"


def trial(folder, clip, device, many=14):
    """Stitches a picture and a film with this device: (seconds a frame of 5760x2880, what is wrong or None). Where the frames are too quick to tell from the start of the
    program, the seconds are with that start: too many rather than too few"""
    from . import picture
    _, wrong = _instant(folder, "frames", clip, folder / "one", "--size", "1920x960", "--start", 7, "--count", 1, device=device)
    if wrong:
        return None, wrong
    seen = picture.read(folder / "one" / "7.png")[..., ::-1]
    for name, most in PLACES.items():
        at = synthetic.find(seen, name)
        if not at or np.hypot(*at) > most:
            return None, f"the picture is wrong: the {name} mark is {'not there' if not at else f'{np.hypot(*at):.1f} degrees off'}"
    times = []
    for n in (2, 2, many):                     # the difference is without the start; the first one may also have to compile
        s, wrong = _instant(folder, "video", clip, folder / "film.mp4", "--size", "5760x2880", "--count", n, device=device)
        if wrong:
            return None, wrong
        times.append(s)
    from . import probe
    if probe.video(folder / "film.mp4").get("width") != 5760:
        return None, "the film cannot be read again"
    alone = times[2] - min(times[:2])
    return (alone / (many - 2) if alone > .5 else times[2] / many), None


def proof():
    """The made-up clip through every device that could be used. The best that works is remembered if it is not the first (chip.kept)"""
    import pyopencl as cl
    try:
        found = chip.devices(cl)
    except chip.Lacks:
        found = []
    if not found:
        return
    with tempfile.TemporaryDirectory(prefix="instant-doctor-", ignore_cleanup_errors=True) as d:
        d, good = Path(d), []
        try:
            clip = synthetic.make(d / "made.insv")
        except (OSError, RuntimeError, ValueError) as e:
            yield BAD, "test stitch", f"the made-up clip could not be written: {e}", None
            return
        for x in found:
            name = x.name.strip()
            if good and not x.type & cl.device_type.GPU:
                continue                       # the processor is not better than a chip that works
            seconds, wrong = trial(d, clip, name, 14 if x.type & cl.device_type.GPU else 5)
            if wrong:
                yield BAD, "test stitch", f"{name}: {wrong}", None
            else:
                good.append((seconds, name))
                yield GOOD, "test stitch", f"{name}: the picture is right. A made-up 360 video of 5760x2880 {f'makes about {1 / seconds:.1f} frames a second' if seconds < 1 else f'takes about {seconds:.0f} seconds a frame'}; the camera's large files take longer", None
        if good and not os.environ.get("INSTANT_DEVICE"):
            quick, best = min(good)
            first = next((s for s, name in good if name == found[0].name.strip()), None)
            if best != found[0].name.strip() and (first is None or quick < first / 1.5):          # so short a measurement does not tell more
                chip.keep(best)
                yield NOTE, "graphics chip", f"from now on instant uses {best}. INSTANT_DEVICE names another", None


def doctor(quick=False, save=None):
    """Prints it all. 0 if instant works here, 1 if not, 3 if a driver for the processor would help on Windows"""
    lines, bad, width = [], [], min(shutil.get_terminal_size().columns - 1, 160)

    def say(text):
        print(text, flush=True)
        lines.append(text)
    say("instant looks at this computer. It changes nothing on it.\n")
    for part in (computer, graphics, films, calculations, chip_video, extras, room, *([] if quick else [proof])):
        if part is proof and (graphics, BAD) in bad:
            continue
        if part is proof:
            say("\nNow a small made-up clip is stitched, as proof. That takes from half a minute to some minutes.")
        try:
            for state, name, text, fix in part():
                say("\n".join(textwrap.wrap(f"{state:>8}  {name}: {text}", width, subsequent_indent=" " * 10, break_on_hyphens=False)) + (f"\n{'':10}> {fix}" if fix else ""))
                bad.append((part, state))
        except Exception as e:                 # one part that fails must not hide the others
            say(f"{BAD:>8}  {part.__name__}: could not be looked at ({type(e).__name__}: {e})")
            bad.append((part, BAD))
    worked = any(p is proof and s == GOOD for p, s in bad)
    lacks = any(s == BAD for p, s in bad if p is not proof)
    say("\n" + ("instant works on this computer." if worked else "instant does not work here yet: see what is MISSING above." if lacks or not quick else "Nothing is missing. Without --quick a made-up clip is stitched as proof."))
    if save:
        Path(save).write_text("\n".join(lines) + "\n", encoding="utf-8")
    undrawn = system.WINDOWS and not worked and any(p is graphics and s == BAD for p, s in bad)
    return 0 if worked or quick and not lacks else 3 if undrawn else 1
