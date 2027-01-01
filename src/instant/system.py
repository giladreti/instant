"""What Windows has in other places than Linux, or not at all. On Linux everything here is as it was where it is used"""
import _thread
import contextlib
import gc
import multiprocessing
import os
import shutil
import signal
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

WINDOWS = os.name == "nt"
FIFOS = hasattr(os, "mkfifo")                  # pipes with names, without which ffmpeg cannot stitch
PIPE = 1 << 20                                 # bytes that a pipe between two processes holds, where one can say so

if WINDOWS:
    import ctypes
    from ctypes import wintypes
    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel.OpenProcess.restype, _kernel.OpenProcess.argtypes = wintypes.HANDLE, [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel.GetProcessIoCounters.argtypes = _kernel.GetProcessTimes.argtypes = None
    _kernel.GetTickCount64.restype = ctypes.c_uint64

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)
    def _closed(event):
        """The window is closed, or the person logs off: Windows ends us when this returns, or after five seconds. Until then it is a Ctrl-C, so that temporary files go"""
        if event not in (2, 5, 6):
            return False
        _thread.interrupt_main()
        time.sleep(10)
        return True


def begin():
    """Before anything else in a program that people start: text is UTF-8 everywhere, which takes a second Python on Windows, and there is an ffmpeg"""
    if not WINDOWS:
        return
    if not sys.flags.utf8_mode:
        with contextlib.suppress(KeyboardInterrupt):             # both get a Ctrl-C, and the other one tidies up
            p = subprocess.Popen([sys.executable, "-m", "instant", *sys.argv[1:]], env={**os.environ, "PYTHONUTF8": "1"})
            while True:
                try:
                    sys.exit(p.wait())
                except KeyboardInterrupt:
                    continue
    os.environ["PYTHONUTF8"] = "1"
    _kernel.SetConsoleCtrlHandler(_closed, True)
    ffmpeg()
    for f in Path(sys.prefix, "Library", "bin").glob("intelocl64.dll"):              # the extra `processor`: OpenCL finds drivers by the registry, or by this
        short = ctypes.create_unicode_buffer(1024)                                   # it cannot find its own parts below a folder like C:\\Users\\Zoé, but by the short name
        _kernel.GetShortPathNameW(str(f), short, 1024)
        os.environ.setdefault("OCL_ICD_FILENAMES", short.value or str(f))


def administrator():
    """Whether this runs with an administrator's rights on Windows, where OpenCL takes drivers from the registry only"""
    return WINDOWS and bool(ctypes.windll.shell32.IsUserAnAdmin())


def _copy(there, to):
    """In our cache, under a name of our own"""
    from . import programs
    ours = programs.home().with_name("windows") / to
    if not ours.is_file() or ours.stat().st_size != there.stat().st_size:
        ours.parent.mkdir(parents=True, exist_ok=True)
        part = ours.with_suffix(f".{os.getpid()}")
        shutil.copyfile(there, part)
        with contextlib.suppress(PermissionError):                # another instant was quicker, and uses it
            part.replace(ours)
        part.unlink(missing_ok=True)
    return ours


def runtime():
    """numba needs Microsoft's C++ runtime, which a fresh Windows does not have. numpy brings it under a name of its own; once loaded by the right name, others find it"""
    try:
        ctypes.WinDLL("msvcp140.dll")
    except OSError:
        import numpy
        for f in Path(numpy.__file__).parent.with_name("numpy.libs").glob("msvcp140-*.dll"):
            ctypes.WinDLL(str(_copy(f, "msvcp140.dll")))
            break


def ffmpeg():
    """Windows: puts the ffmpeg of the package imageio-ffmpeg first on the path, under the name that everything here calls it by"""
    try:
        import imageio_ffmpeg
        there = Path(imageio_ffmpeg.get_ffmpeg_exe())
    except (ImportError, RuntimeError):
        return                                                    # then one that is on the path has to do
    os.environ["PATH"] = f"{_copy(there, 'ffmpeg.exe').parent}{os.pathsep}{os.environ.get('PATH', '')}"


# --- workers

def workers(n):
    """A pool for the tables of the frames. Forked processes share what was made before; Windows has none, and threads do: most of the work is in C, which lets others run"""
    if threads():
        return ThreadPoolExecutor(n)
    return ProcessPoolExecutor(n, mp_context=multiprocessing.get_context("fork"), initializer=gc.freeze)


def threads():
    return WINDOWS or os.environ.get("INSTANT_WORKERS") == "threads"


# --- pipes

def widen(pipe):
    """No more than so much for one user"""
    with contextlib.suppress(ImportError, OSError):
        import fcntl
        fcntl.fcntl(pipe, fcntl.F_SETPIPE_SZ, PIPE)


def write(pipe, data):
    """os.write, with the error that Linux has when nobody reads any more"""
    try:
        return os.write(pipe, data)
    except BrokenPipeError:
        raise
    except OSError as e:
        if WINDOWS and e.errno == 22:
            raise BrokenPipeError from None
        raise


# --- other processes

def _asked(pid, function, *results):
    handle = _kernel.OpenProcess(0x1000, False, pid)              # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    try:
        return bool(function(wintypes.HANDLE(handle), *map(ctypes.byref, results)))
    finally:
        _kernel.CloseHandle(handle)


def moved(pid):
    """How much a process has read and written, pipes and files; 0 when it has ended"""
    if WINDOWS:
        n = (ctypes.c_uint64 * 6)()                               # three numbers of times, then bytes read, written and other
        return n[3] + n[4] if _asked(pid, _kernel.GetProcessIoCounters, n) else 0
    with contextlib.suppress(OSError), open(f"/proc/{pid}/io") as f:
        return sum(int(l.split()[1]) for l in f if l.startswith(("rchar", "wchar")))
    return 0


def worked(pid):
    """The processor time it has used, or None"""
    if WINDOWS:
        t = [ctypes.c_uint64() for _ in range(4)]                 # begun, ended, in the kernel, outside
        return t[2].value + t[3].value if _asked(pid, _kernel.GetProcessTimes, *t) else None
    with contextlib.suppress(OSError), open(f"/proc/{pid}/stat") as f:
        return sum(map(int, f.read().rsplit(")", 1)[1].split()[11:13]))


def spawn(command, gentle=False, **how):
    """A process that `stop` can end with all that it starts. gentle: with less claim to the processor"""
    if WINDOWS:
        return subprocess.Popen(command, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | gentle * subprocess.BELOW_NORMAL_PRIORITY_CLASS, **how)
    return subprocess.Popen(command, start_new_session=True, preexec_fn=(lambda: os.nice(5)) if gentle else None, **how)


def stop(process):
    """Ends the process and the ffmpeg and workers it started"""
    process.stopped = True
    if WINDOWS:
        if process.poll() is None:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(5)
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(5)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()
    except ProcessLookupError:
        pass


def stopped(process):
    """Whether it was ended from here"""
    return WINDOWS and getattr(process, "stopped", False) and process.returncode != 0 or process.returncode in (-signal.SIGTERM, 128 + signal.SIGTERM, *([] if WINDOWS else [-signal.SIGKILL]))


# --- sleep

def slept():
    """Seconds the computer has slept since it was started"""
    if WINDOWS:
        t = ctypes.c_uint64()
        _kernel.QueryUnbiasedInterruptTime(ctypes.byref(t))
        return _kernel.GetTickCount64() / 1e3 - t.value / 1e7
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.clock_gettime(time.CLOCK_MONOTONIC)


@contextlib.contextmanager
def awake():
    """Keeps the computer from going to sleep because nobody touches it, where that can be asked for"""
    if WINDOWS:
        _kernel.SetThreadExecutionState(ctypes.c_uint(0x80000001))                # ES_CONTINUOUS, ES_SYSTEM_REQUIRED
        try:
            yield
        finally:
            _kernel.SetThreadExecutionState(ctypes.c_uint(0x80000000))
        return
    lock = None
    with contextlib.suppress(OSError):
        lock = subprocess.Popen(["systemd-inhibit", "--what=idle:sleep", "--who=instant", "--why=a video is being made", "tail", f"--pid={os.getpid()}", "-f", "/dev/null"],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        yield
    finally:
        if lock:
            with contextlib.suppress(OSError):
                os.killpg(lock.pid, 15)
            lock.wait()
