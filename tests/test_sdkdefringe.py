"""The SDK's defringe around its network, against what its pipeline had (.oracle/filters_net/*_df, made with tools/sdk/gdb/nets.gdb)"""
import json, os, cv2, pytest
from clstep import *
from instant import sdkdefringe, sdknet
from test_colorplus import picture
CAPS = [p.parent for p in sorted((ROOT / ".oracle").glob("filters_net/*_df/man.json"))]

class Known:
    """The network's results, as captured"""
    def __init__(s, d, shape): s.d, s.shape, s.n = d, shape, 0; s.seen = []
    def __call__(s, planes): a = np.fromfile(s.d / f"inf{s.n}_out.bin", "<f4").reshape(2, *s.shape); s.seen.append(planes); s.n += 1; return a

@pytest.mark.parametrize("d", CAPS, ids=lambda d: d.name)
def test_pipeline(d):
    man = json.load(open(d / "man.json")); _, h, w = man["fringe0_in"]; W, H = sdknet.seen((w, h)); P = build(sdkdefringe.source((w, h))); net = Known(d, (H, W)); C = sdkdefringe.Change(net, 30); n = 0
    while f"fringe{n}_out" in man:
        a, want = (np.fromfile(d / f"fringe{n}_{k}.bin", np.uint8).reshape(h, w, 4)[::-1].copy() for k in ("in", "out")); a[..., 3] = 255
        s = picture(P.seen, (W, H), a); c = C(s); assert C.on == bool(man[f"fringe{n}_on"])
        assert (picture(P.apply, (w, h), a, c)[..., :3] != want[..., :3]).sum() == 0
        assert (cv2.imread(str(d / f"{n}.png"))[..., ::-1] != want[..., :3]).sum() == 0      # which way up
        n += 1
    assert n; print(d.name, n, "frames,", net.n, "with fringes")
    for i, p in enumerate(net.seen): assert (np.fromfile(d / f"inf{i}_in.bin", np.uint8 if man[f"inf{i}_in"][0] & 7 == 0 else "<f4").reshape(3, H, W) != p).sum() == 0

@pytest.mark.skipif(not CAPS or not (ROOT / ".sdk/sdk/bin/models").exists(), reason="needs the SDK")
def test_network():
    """The network run by instant.sdknet gives what it gave in the pipeline, and the same each time"""
    for d in CAPS:
        man = json.load(open(d / "man.json")); _, h, w = man["fringe0_in"]; W, H = sdknet.seen((w, h)); net = sdknet.Defringe(sdknet.folder(ROOT / ".sdk/sdk"), (w, h), d.name.startswith("air"))
        for i in range(sum(k.startswith("inf") and k.endswith("out") for k in man)):
            x = np.fromfile(d / f"inf{i}_in.bin", "<f4").reshape(3, H, W); want = np.fromfile(d / f"inf{i}_out.bin", "<f4").reshape(2, H, W)
            for _ in range(2): assert (net(x) != want).sum() == 0
        net.close()
