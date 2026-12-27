"""The recording date: on the made-up clip with dates put in, and on a copy of a real one. Never on anybody's files"""
import datetime as dt, os, shutil, struct, subprocess, sys
from pathlib import Path
import numpy as np, pytest
import synthetic as s
from instant import cli, meta, redate, render

OLD, UTC = dt.datetime(2018, 10, 6, 22, 31, 38), dt.datetime(2018, 10, 6, 20, 31, 38)
milli = lambda t: int((t - dt.datetime(1970, 1, 1)).total_seconds() * 1000)

@pytest.fixture(autouse=True)
def book(tmp_path, monkeypatch): monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))

@pytest.fixture(scope="module")
def dated(tmp_path_factory):
    """The made-up clip with an X4's dates, and one from another day that is not the recording's"""
    d = tmp_path_factory.mktemp("dated")
    trail = s._trailer
    def trailer(*a):
        b = trail(*a); n, = struct.unpack("<I", b[-40:-36]); index = len(b) - 78 - struct.unpack("<HI", b[-78:-72])[1]
        more = s._field(7, int(OLD.strftime("%Y%m%d%H%M%S"))) + s._field(36, milli(UTC) + 7) + s._field(98, s._field(1, 5) + s._field(3, milli(UTC)) + s._field(4, milli(UTC) - 90 * 86400000))
        size = struct.unpack_from("<BBII", b, index)[2]                          # the metadata comes first
        table = b"".join(struct.pack("<BBII", k, f, m + (len(more) if k == 1 else 0), at + (len(more) if at else 0)) for k, f, m, at in struct.iter_unpack("<BBII", b[index:len(b) - 78]))
        return b[:size] + more + b[size:index] + table + b[-78:-40] + struct.pack("<I", n + len(more)) + b[-36:]
    s._trailer = trailer
    try: path = s.make(d / "VID_20181006_223138_00_001.insv", False)
    finally: s._trailer = trail
    b = bytearray(path.read_bytes())
    for kind in (b"mvhd", b"tkhd", b"mdhd"):
        at = b.find(kind)
        while at > 0: struct.pack_into(">II", b, at + 8, *[milli(UTC) // 1000 + redate.SINCE_1904] * 2); at = b.find(kind, at + 4)
    path.write_bytes(b); os.utime(path, ns=(10**18 + 5, 10**18 + 7)); return path

@pytest.fixture
def clip(dated, tmp_path): return Path(shutil.copy2(dated, tmp_path))

def test_places(clip):
    found = redate.places(clip); assert found[0].when == OLD and sum(p.kind == "mp4" for p in found) == 2 + 3 * 4 and sum(p.kind == "ms" for p in found) == 3

@pytest.mark.parametrize("to, new", [("2026", "2026-10-06 22:31:38"), ("2020-02-29", "2020-02-29 22:31:38"), ("2026-10-06 01:02", "2026-10-06 01:02:00"), ("+3h", "2018-10-07 01:31:38"), ("-1d12h", "2018-10-05 10:31:38")])
def test_only_the_date_changes(clip, to, new):
    before, seen, time = clip.read_bytes(), render.Clip.open(clip), clip.stat().st_mtime_ns
    c = redate.plan(clip, to); assert clip.read_bytes() == before                                      # a plan writes nothing
    redate.write(c); after = clip.read_bytes(); assert str(c.new) == new and clip.stat().st_mtime_ns == time and len(after) == len(before)
    changed = np.flatnonzero(np.frombuffer(before, "u1") != np.frombuffer(after, "u1")); allowed = {i for at, old, _ in c.places for i in range(at, at + len(old))}
    assert len(changed) and set(changed.tolist()) <= allowed
    assert str(meta.read(clip)["creation_time"]) == dt.datetime.fromisoformat(new).strftime("%Y%m%d%H%M%S")
    by = c.new - c.old; found = redate.places(clip)
    assert all(p.when == UTC + by for p in found if p.kind == "mp4") and sum(p.when == UTC - dt.timedelta(days=90) for p in found) == 1       # another day's stays
    again = render.Clip.open(clip); a, b = dict(seen.meta), dict(again.meta); a.pop("creation_time"), b.pop("creation_time"); assert a == b
    redate.write(redate.plan_undo(clip), note=False); assert clip.read_bytes() == before and clip.stat().st_mtime_ns == time

def test_undo_goes_back_step_by_step(clip, tmp_path):
    first = clip.read_bytes(); redate.write(redate.plan(clip, "2026")); second = clip.read_bytes(); redate.write(redate.plan(clip, "+1h"))
    moved = clip.rename(tmp_path / "elsewhere.insv")
    for want in (second, first): redate.write(redate.plan_undo(moved), note=False); assert moved.read_bytes() == want
    with pytest.raises(ValueError, match="no change"): redate.plan_undo(moved)

def test_refuses(clip, tmp_path):
    before = clip.read_bytes()
    for bad in ("", "yesterday", "2026-13-01", "1890", "+999999999d", "2026-10-06T"):
        with pytest.raises(ValueError): redate.plan(clip, bad)
    with pytest.raises(ValueError, match="does not fit"): redate.plan(clip, "2045")                 # the MP4 header ends in 2040
    c = redate.plan(clip, "2026"); redate.write(redate.plan(clip, "2025")); changed = clip.read_bytes()
    with pytest.raises(ValueError, match="has changed"): redate.write(c)
    assert clip.read_bytes() == changed != before
    (tmp_path / "no.insv").write_bytes(before[:-10])
    with pytest.raises(ValueError): redate.places(tmp_path / "no.insv")

def test_puts_back_after_a_failure(clip, monkeypatch):
    before, put, n = clip.read_bytes(), redate._put, []
    def broken(path, pieces):
        n.append(1); put(path, pieces[:3] if len(n) == 1 else pieces)
        if len(n) == 1: raise OSError("disk full")
    monkeypatch.setattr(redate, "_put", broken)
    with pytest.raises(OSError): redate.write(redate.plan(clip, "2026"))
    assert clip.read_bytes() == before

def test_command(clip, capsys):
    before = clip.read_bytes()
    cli.main(["date", str(clip)]); assert "recorded 2018-10-06 22:31:38" in capsys.readouterr().out
    cli.main(["date", str(clip), "--set", "2026"]); assert "-> 2026-10-06" in (out := capsys.readouterr().out) and "Nothing was written" in out and clip.read_bytes() == before
    cli.main(["date", str(clip), "--set=-3h", "--write"]); assert redate.places(clip)[0].when == OLD - dt.timedelta(hours=3)
    cli.main(["date", str(clip), "--undo", "--write"]); assert clip.read_bytes() == before
    with pytest.raises(SystemExit): cli.main(["date", str(clip), "--write"])
