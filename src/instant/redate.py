"""The recording date inside a camera file, for a camera whose clock was wrong. The only thing in instant that writes to camera files, see docs/date.md:
a few numbers in place, each as long as before; no other byte, not the name, not the file's own time."""
import datetime as dt
import hashlib
import json
import os
import re
import struct
from dataclasses import dataclass
from pathlib import Path

from . import meta

SINCE_1904 = 2082844800                        # seconds to 1970
NEAR = dt.timedelta(days=2)                    # a time in the file is the recording's if it is this close: the MP4 header has UTC, and the zone is not known
TEXT = re.compile(rb"(?<![0-9.])(\d{4})([:\-])(\d\d)\2(\d\d)([ T])(\d\d):(\d\d):(\d\d)(?![0-9])")
MILLISECONDS = (36,), (98, 3), (98, 4)         # fields of the metadata with the time of day in UTC
EPOCH = dt.datetime(1970, 1, 1)


@dataclass(frozen=True)
class Place:
    """One stored date"""
    at: int
    old: bytes
    kind: str                                  # decimal, ms, mp4 or text
    when: dt.datetime
    where: str

    def moved(self, by):
        """Its bytes when the recording moves by this time"""
        t = self.when + by
        try:
            if self.kind == "decimal":
                new = _varint(int(t.strftime("%Y%m%d%H%M%S")))
            elif self.kind == "ms":
                new = _varint((t - EPOCH) // dt.timedelta(milliseconds=1))
            elif self.kind == "mp4":
                new = ((t - EPOCH) // dt.timedelta(seconds=1) + SINCE_1904).to_bytes(len(self.old), "big")
            else:
                a, b = (self.old[i:i + 1].decode() for i in (4, 10))
                new = t.strftime(f"%Y{a}%m{a}%d{b}%H:%M:%S").encode()
        except (OverflowError, ValueError):
            new = b""
        if len(new) != len(self.old):
            raise ValueError(f"{self.where}: {t} does not fit there")
        return new


@dataclass(frozen=True)
class Change:
    path: Path
    size: int
    old: dt.datetime
    new: dt.datetime
    places: tuple                              # (offset, bytes now, bytes then)


def _varint(n):
    out = b""
    if n < 0:
        raise ValueError
    while n > 127:
        out, n = out + bytes([n & 127 | 128]), n >> 7
    return out + bytes([n])


# ---- reading

def _numbers(b, base, path=()):
    """(field path, offset, bytes, value) of the whole numbers in a protobuf message, and in message 98 of the metadata"""
    i = 0
    while i < len(b):
        k, i = meta._varint(b, i)
        at = i
        if k & 7 == 0:
            v, i = meta._varint(b, i)
            yield (*path, k >> 3), base + at, b[at:i], v
        elif k & 7 == 2:
            n, i = meta._varint(b, i)
            if not path and k >> 3 == 98:
                yield from _numbers(b[i:i + n], base + i, (98,))
            i += n
        else:
            i += {1: 8, 5: 4}[k & 7]


def _noted(path):
    at, n = meta.records(path)[meta.METADATA]
    with open(path, "rb") as f:
        f.seek(at)
        b = f.read(n)
    for field, at, old, v in _numbers(b, at):
        if field == (7,):
            try:
                yield Place(at, old, "decimal", dt.datetime.strptime(str(v), "%Y%m%d%H%M%S"), "the camera's notes")
            except ValueError:
                pass
        elif field in MILLISECONDS and 0 < v < 1 << 42:
            yield Place(at, old, "ms", EPOCH + dt.timedelta(milliseconds=v), "the camera's notes, UTC")


def _boxes(f, at, end):
    """The time stamps of an MP4 header"""
    while at + 8 <= end:
        f.seek(at)
        size, kind = struct.unpack(">I4s", f.read(8))
        head = 8
        if size == 1:
            size, head = struct.unpack(">Q", f.read(8))[0], 16
        elif size == 0:
            size = end - at
        if size < head or at + size > end:
            return
        if kind in (b"moov", b"trak", b"mdia"):
            yield from _boxes(f, at + head, at + size)
        elif kind in (b"mvhd", b"tkhd", b"mdhd"):
            b = f.read(20)
            n = 8 if b[0] == 1 else 4
            for i in (4, 4 + n):
                v = int.from_bytes(b[i:i + n], "big")
                if v and v < 1 << 34:
                    yield Place(at + head + i, b[i:i + n], "mp4", EPOCH + dt.timedelta(seconds=v - SINCE_1904), "the MP4 header, UTC")
        at += size


def _exif(f):
    """The dates in front of a JPEG's picture"""
    at = 2
    while True:
        f.seek(at)
        head = f.read(4)
        if len(head) < 4 or head[0] != 255 or head[1] == 0xDA:
            return
        n = struct.unpack(">H", head[2:])[0]
        b = f.read(max(0, n - 2))
        for m in TEXT.finditer(b):
            try:
                yield Place(at + 4 + m.start(), m[0], "text", dt.datetime(*(int(m[i]) for i in (1, 3, 4, 6, 7, 8))), "the photo's EXIF")
            except ValueError:
                pass
        at += 2 + max(2, n)


def places(path):
    """Every date in a clip, small copy or photo, the camera's own first. Only reads"""
    out = list(_noted(path))
    out.sort(key=lambda p: p.kind != "decimal")
    if not out or out[0].kind != "decimal":
        raise ValueError(f"{path}: no recording date in the camera's notes")
    with open(path, "rb") as f:
        head = f.read(8)
        out += _exif(f) if head[:2] == b"\xff\xd8" else _boxes(f, 0, f.seek(0, 2) - _trailer(f))
    return out


def _trailer(f):
    f.seek(-40, 2)
    return struct.unpack("<I", f.read(4))[0]


# ---- what would change

def _day(old, text):
    """The new date for `text`: a year, a day, a day and time, or a shift"""
    t = text.strip()
    try:
        if re.fullmatch(r"\d{4}", t):
            new = old.replace(year=int(t))
        elif re.fullmatch(r"\d{4}-\d\d-\d\d", t):
            new = dt.datetime.combine(dt.date.fromisoformat(t), old.time())
        elif re.fullmatch(r"\d{4}-\d\d-\d\d[ T]\d\d:\d\d(:\d\d)?", t):
            new = dt.datetime.fromisoformat(t)
        elif re.fullmatch(r"[+-](\d+[dhms])+", t):
            by = dt.timedelta(seconds=sum(int(n) * {"d": 86400, "h": 3600, "m": 60, "s": 1}[u] for n, u in re.findall(r"(\d+)([dhms])", t)))
            new = old + by if t[0] == "+" else old - by
        else:
            raise ValueError("a date is a year (2026), a day (2026-10-06), a day and time (\"2026-10-06 22:31:38\") or a shift (+3h, -1d12h)")
    except OverflowError:
        raise ValueError(f"{t} is too far") from None
    except ValueError as e:
        raise ValueError(f"{t!r} for a recording of {old}: {e}") from None
    if not 1971 <= new.year <= 2100:
        raise ValueError(f"{new}: the year must be from 1971 to 2100")
    return new


def plan(path, to):
    """The Change that sets the date, all times of the recording moving alike. Writes nothing"""
    path = Path(path).resolve()
    found = places(path)
    old = found[0].when
    new = _day(old, to)
    if new == old:
        return Change(path, path.stat().st_size, old, new, ())
    return Change(path, path.stat().st_size, old, new, tuple(sorted((p.at, p.old, p.moved(new - old)) for p in found if abs(p.when - old) <= NEAR)))


def _book():
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "instant" / "dates.jsonl"


def plan_undo(path):
    """The Change that takes the last one back, from the list `write` keeps. It is known by its bytes, so the file may have been moved"""
    path = Path(path).resolve()
    size, lines = path.stat().st_size, _book().read_text().splitlines() if _book().is_file() else []
    with open(path, "rb") as f:
        for line in reversed(lines):
            d = json.loads(line)
            both = [(at, bytes.fromhex(new), bytes.fromhex(old)) for at, old, new in d["places"]]
            if d["size"] == size and all(_at(f, at, len(now)) == now for at, now, _ in both):
                return Change(path, size, dt.datetime.fromisoformat(d["new"]), dt.datetime.fromisoformat(d["old"]), tuple(both))
    raise ValueError(f"{path.name}: there is no change of the date to take back")


def _at(f, at, n):
    f.seek(at)
    return f.read(n)


# ---- writing

def _rest(path, change):
    """A checksum of all the bytes that must stay"""
    h, at = hashlib.sha256(), 0
    with open(path, "rb") as f:
        for start, old, _ in [*change.places, (change.size, b"", b"")]:
            while at < start:
                data = f.read(min(1 << 24, start - at))
                if not data:
                    raise ValueError(f"{path}: shorter than before")
                h.update(data)
                at += len(data)
            f.seek(len(old), 1)
            at += len(old)
        h.update(f.read())
    return h.digest()


def _put(path, pieces):
    with open(path, "r+b") as f:
        for at, data in pieces:
            f.seek(at)
            f.write(data)
        f.flush()
        os.fsync(f.fileno())


def write(change, note=True):
    """Do it: only where every place still has the bytes it had, and with all other bytes compared before and after. If anything goes
    wrong the old ones are put back. note: remember it for `plan_undo`"""
    path, now = change.path, change.path.stat()
    if not change.places:
        return
    with open(path, "rb") as f:
        if now.st_size != change.size or any(_at(f, at, len(old)) != old for at, old, _ in change.places):
            raise ValueError(f"{path} has changed since it was read; nothing was written")
    before = _rest(path, change)
    if note:
        _book().parent.mkdir(parents=True, exist_ok=True)
        with open(_book(), "a") as f:
            f.write(json.dumps({"file": str(path), "size": change.size, "old": str(change.old), "new": str(change.new),
                                "places": [(at, old.hex(), new.hex()) for at, old, new in change.places]}) + "\n")
            f.flush()
            os.fsync(f.fileno())
    try:
        _put(path, [(at, new) for at, _, new in change.places])
        if path.stat().st_size != change.size or _rest(path, change) != before:
            raise ValueError(f"{path}: other bytes are not as before; the old date is back")
    except BaseException:
        _put(path, [(at, old) for at, old, _ in change.places])
        raise
    finally:
        os.utime(path, ns=(now.st_atime_ns, now.st_mtime_ns))
