"""Without the SDK, or with something else in its place, there is a clear error"""
from pathlib import Path
import numpy as np, pytest
from insv import cli, sdknet

def fake(d):
    for f in (sdknet.LIBRARY, *("bin/models/" + m for m in (sdknet.COLORPLUS, sdknet.DEFRINGE, sdknet.DEFRINGE_AIR, sdknet.FLOW))):
        (d / f).parent.mkdir(parents=True, exist_ok=True); (d / f).write_bytes(b"x")
    return d

def test_no_folder(monkeypatch, tmp_path):
    monkeypatch.delenv("INSV_SDK", raising=False)
    with pytest.raises(ValueError, match="--sdk or INSV_SDK"): sdknet.folder()
    with pytest.raises(ValueError, match="no lib/libMediaSDK.so"): sdknet.folder(tmp_path)

def test_not_the_library(tmp_path):
    for make in (sdknet.Colorplus, sdknet.Flow, lambda f: sdknet.Defringe(f, (1024, 512))):
        with pytest.raises(ValueError, match="stopped: .*libMediaSDK.so"): make(sdknet.folder(fake(tmp_path)))

def test_no_flow_model(tmp_path):
    (fake(tmp_path) / "bin/models" / sdknet.FLOW).unlink()
    with pytest.raises(ValueError, match="AI stitch"): sdknet.Flow(sdknet.folder(tmp_path))

def test_stitch_without_sdk(monkeypatch, tmp_path):
    monkeypatch.delenv("INSV_SDK", raising=False)
    from insv import web
    with pytest.raises(ValueError, match="--sdk or INSV_SDK"): web._stitch({"stitch": "sdk-ai"}, "optflow")

NET = sorted((O := Path(__file__).resolve().parent.parent / ".oracle").glob("stitches_net_*.npz"))

@pytest.mark.skipif(not NET, reason="no captures")
def test_flow_bits():
    """In its own process the AI stitch's network gives the bits it gave inside the SDK's run"""
    f = sdknet.Flow(sdknet.folder(O.parent / ".sdk/sdk"))
    try:
        for p in NET:
            with np.load(p) as d:
                for a, b in zip(d["taken"], d["given"]): assert (f(a).view(np.uint32) == b.view(np.uint32)).all(), p.name
    finally: f.close()
