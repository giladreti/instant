"""Networks that go on running between the web page's previews"""
import subprocess, sys, time
from pathlib import Path
import numpy as np, pytest
from instant import keeper, sdknet

O = Path(__file__).resolve().parent.parent / ".oracle"
NET = sorted(O.glob("stitches_net_*.npz"))

class Fake:
    """In place of sdknet.Network: gives its input back, twice"""
    made = []
    def __init__(self, sdk, model, size, iso):
        if model == "broken": raise ValueError("it could not be opened")
        self.sizes, self.open, self.process = (4, 8), True, type("P", (), {"poll": lambda p: None if self.open else 1})()
        Fake.made.append(self)
    def run(self, data):
        if data == b"stop": self.open = False; raise ValueError("the network stopped")
        return 2 * data
    def close(self): self.open = False

@pytest.fixture
def kept(tmp_path, monkeypatch):
    Fake.made = []; k = keeper.Keeper(tmp_path / "networks", Fake, idle=60); monkeypatch.setenv(keeper.SOCKET, k.path)
    yield k
    k.close(); end = time.time() + 5
    while any(n.open for n in Fake.made) and time.time() < end: time.sleep(.02)          # one may have been in use until just now
    assert not any(n.open for n in Fake.made)

def ask(model="a", size=(0, 0)): return keeper.ask((4, 8), "sdk", model, size, 0)

def test_one_network_for_many_programs(kept):
    for i in range(3):
        n = ask(); assert n.run(b"abcd") == b"abcdabcd" and n.run(b"efgh") == b"efghefgh"; n.close()
    assert len(Fake.made) == 1
    other = ask(size=(8, 4)); assert other.run(b"abcd") == b"abcdabcd" and len(Fake.made) == 2; other.close()

def test_two_programs_at_once(kept, monkeypatch):
    monkeypatch.setattr(keeper, "PATIENCE", .2)
    a, b = ask(), ask()
    assert a.run(b"1234") == b"12341234" and b.run(b"5678") == b"56785678" and len(Fake.made) == 2
    a.close(); b.close()

def test_errors_arrive(kept):
    with pytest.raises(ValueError, match="could not be opened"): ask("broken")
    n = ask()
    with pytest.raises(ValueError, match="network stopped"): n.run(b"stop")
    n.close(); n = ask(); assert n.run(b"abcd") == b"abcdabcd" and len(Fake.made) == 2; n.close()       # a new one, not the one that stopped

def test_unused_ones_end(tmp_path, monkeypatch):
    Fake.made = []; k = keeper.Keeper(tmp_path / "networks", Fake, idle=.3); monkeypatch.setenv(keeper.SOCKET, k.path)
    ask().close(); end = time.time() + 5
    while Fake.made[0].open and time.time() < end: time.sleep(.05)
    assert not Fake.made[0].open; k.close()

def test_without_a_keeper(tmp_path, monkeypatch):
    monkeypatch.delenv(keeper.SOCKET, raising=False); assert ask() is None
    monkeypatch.setenv(keeper.SOCKET, str(tmp_path / "gone")); assert ask() is None

@pytest.mark.skipif(not NET, reason="no captures")
def test_same_bits(tmp_path, monkeypatch):
    """The AI stitch's network, kept and used by one program after another, gives the bits it gave inside the SDK's run, and ends with the program that keeps it"""
    sdk = str(O.parent / ".sdk/sdk")
    p = subprocess.Popen([sys.executable, "-c", f"import time; from instant import keeper, sdknet; k = keeper.Keeper({str(tmp_path / 'networks')!r}, sdknet.Network); print('on', flush=True); time.sleep(100)"], stdout=subprocess.PIPE, text=True)
    try:
        p.stdout.readline(); monkeypatch.setenv(keeper.SOCKET, str(tmp_path / "networks")); times = []
        for _ in range(2):
            for file in NET:
                d = np.load(file); t = time.time(); f = sdknet.Flow(sdk); times.append(time.time() - t)
                assert f.kept and all((f(a).view(np.uint32) == b.view(np.uint32)).all() for a, b in zip(d["taken"], d["given"])), file.name; f.close()
        print("opening, s:", [round(t, 2) for t in times])
        assert len(children := [int(c) for c in Path(f"/proc/{p.pid}/task").glob("*/children") for c in c.read_text().split()]) == 1
    finally: p.kill(); p.wait()
    time.sleep(3); assert not Path(f"/proc/{children[0]}").exists()
