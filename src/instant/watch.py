"""An export has to end. This ends one that waits for something that will not come: a process that has stopped, or one that stands still.
Time is counted in checks, not by the clock: an export that was paused with Ctrl-Z may go on."""
import contextlib
import os
import subprocess
import threading
import time

LIMIT = 300                                    # seconds in which no ffmpeg reads or writes a byte; a slow encoder needs a few for a picture
IDLE = 60                                      # seconds in which a process we wait for does not run at all
STEP = .2


def _moved(pids):
    """How much these processes have read and written, pipes and files"""
    n = 0
    for p in pids:
        with contextlib.suppress(OSError), open(f"/proc/{p}/io") as f:                 # it may have ended
            n += sum(int(l.split()[1]) for l in f if l.startswith(("rchar", "wchar")))
    return n


def _worked(pid):
    """The processor time it has used"""
    with contextlib.suppress(OSError), open(f"/proc/{pid}/stat") as f:
        return sum(map(int, f.read().rsplit(")", 1)[1].split()[11:13]))


def _still(over, state, limit):
    """Waits until `over` is set, or `state` stays the same for `limit` seconds: then True"""
    last, checks = None, 0
    while not over.wait(STEP):
        last, checks = (last, checks + 1) if (now := state()) == last else (now, 0)
        if checks * STEP >= limit:
            return True
    return False


@contextlib.contextmanager
def answering(process):
    """While we wait for an answer of this process: ends it if it does not run, so that the wait ends, too"""
    over = threading.Event()

    def watch():
        if _still(over, lambda: _worked(process.pid), IDLE):
            process.kill()
    t = threading.Thread(target=watch, daemon=True)
    t.start()
    try:
        yield
    finally:
        over.set()
        t.join()


def end(pool):
    """Ends the workers of a ProcessPoolExecutor, which would wait for each of them when it closes"""
    answers = getattr(pool, "_result_queue", None)
    for p in list((getattr(pool, "_processes", None) or {}).values()):
        p.kill()
        p.join()
    if answers:                                # one may have been in the middle of an answer; the pool reads on until nobody can write, and we could
        answers._writer.close()


class Watch(threading.Thread):
    """process: ffmpeg's Popen, or detour.Run; pipes: the _Pipes that feed it; pool: the workers that make the tables"""

    def __init__(self, process, pipes, pool=None):
        super().__init__(daemon=True)
        self.process, self.pipes, self.pool, self.error, self.over = process, pipes, pool, None, threading.Event()
        self.start()

    def run(self):
        pids, released = getattr(self.process, "pids", None) or [self.process.pid], False

        def state():
            nonlocal released
            if self.process.poll() is not None and not released:
                self.release()
                released = True
            return _moved(pids)
        if _still(self.over, state, LIMIT):
            self.error = TimeoutError(f"the export was stopped: ffmpeg has not read or written anything for {LIMIT} s")
            self.process.kill()
            end(self.pool)                     # the tables may be what is missing
            self.release()

    def release(self):
        for p in self.pipes:
            p.release()

    def close(self):
        """Gives the error, if it had to end something"""
        self.over.set()
        self.join()
        self.release()
        return self.error


def _asleep():
    """Seconds the computer has slept since it was started"""
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.clock_gettime(time.CLOCK_MONOTONIC)


@contextlib.contextmanager
def awake(note):
    """Keeps the computer from going to sleep because nobody touches it, where systemd can. A closed lid still sends it to sleep, as a
    laptop at work in a bag gets hot; note(text) is told then: the graphics chip loses its memory, and a picture can come out wrong."""
    before, lock = _asleep(), None
    with contextlib.suppress(OSError):
        lock = subprocess.Popen(["systemd-inhibit", "--what=idle:sleep", "--who=instant", "--why=a video is being made", "tail", f"--pid={os.getpid()}", "-f", "/dev/null"],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        yield
        if _asleep() - before > 1:
            note("the computer slept while this was made, and a picture may have come out wrong: look at it, or make it again")
    finally:
        if lock:
            with contextlib.suppress(OSError):
                os.killpg(lock.pid, 15)
            lock.wait()
