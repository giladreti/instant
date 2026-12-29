"""The OpenCL programs that ffmpeg gets. They are kept, with what Intel's driver makes of them, as compiling takes a second or less for each
of about ten in an export. The driver goes by a program's file name as well as its text, so a program always has the same name."""
import hashlib
import os
import re
from pathlib import Path

MOST = 500                                     # programs; every setting of a slider makes another


# Intel's driver watches the graphics chip's memory while it waits, on one of the processor's threads. With these it sleeps until the kernel wakes it.
WAIT = {"NEOReadDebugKeys": "1", "OverrideEnableKmdNotify": "1", "OverrideKmdNotifyDelayMicroseconds": "0"}


def home():
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "instant" / "programs"


def file(folder, name, text):
    """Where the program is. folder: a temporary one, for it if it cannot be kept"""
    try:
        path = home() / f"{name}-{hashlib.sha256(text.encode()).hexdigest()[:16]}.cl"
        if not re.fullmatch(r"[\w/.-]+", str(path)):                    # other characters mean something to ffmpeg's filters
            raise OSError
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            path.touch()
        else:
            part = path.with_suffix(f".{os.getpid()}")
            part.write_text(text)
            part.replace(path)
            for old in sorted(path.parent.glob("*.cl"), key=lambda p: p.stat().st_mtime)[:-MOST]:
                old.unlink(missing_ok=True)
    except OSError:
        path = Path(folder) / f"{name}.cl"
        path.write_text(text)
        return path
    for key, value in ("NEO_CACHE_PERSISTENT", "1"), ("NEO_CACHE_DIR", str(path.parent)), ("NEO_CACHE_MAX_SIZE", "200000000"), *WAIT.items():
        os.environ.setdefault(key, value)
    return path
