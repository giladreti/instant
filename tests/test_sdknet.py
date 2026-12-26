"""Without the SDK, or with something else in its place, there is a clear error"""
import os
import subprocess
import sys
import time
from pathlib import Path
import numpy as np, pytest
from insv import adjust, cli, sdknet

def fake(d):
    for f in (sdknet.LIBRARY, *("bin/models/" + m for m in (sdknet.COLORPLUS, sdknet.DEFRINGE, sdknet.DEFRINGE_AIR, sdknet.DEFLICKER, sdknet.FLOW))):
        (d / f).parent.mkdir(parents=True, exist_ok=True); (d / f).write_bytes(b"x")
    return d

def test_no_folder(monkeypatch, tmp_path):
    monkeypatch.delenv("INSV_SDK", raising=False)
    with pytest.raises(ValueError, match="--sdk or INSV_SDK"): sdknet.folder()
    with pytest.raises(ValueError, match="no lib/libMediaSDK.so"): sdknet.folder(tmp_path)

def test_not_the_library(tmp_path):
    for make in (sdknet.Colorplus, sdknet.Motion, sdknet.Flow, lambda f: sdknet.Defringe(f, (1024, 512))):
        with pytest.raises(ValueError, match="stopped: .*libMediaSDK.so"): make(sdknet.folder(fake(tmp_path)))

def test_no_flow_model(tmp_path):
    (fake(tmp_path) / "bin/models" / sdknet.FLOW).unlink()
    with pytest.raises(ValueError, match="AI stitch"): sdknet.Flow(sdknet.folder(tmp_path))

def test_no_deflicker_model(tmp_path):
    (fake(tmp_path) / "bin/models" / sdknet.DEFLICKER).unlink()
    with pytest.raises(ValueError, match="deflicker needs"): sdknet.Motion(sdknet.folder(tmp_path))

def test_deflicker_needs_the_sdk_for_video_only(monkeypatch):
    monkeypatch.delenv("INSV_SDK", raising=False)
    a = type("A", (), dict(dict.fromkeys(adjust.SLIDERS, 0), sdk=None, stitch="template", sdk_colorplus=False, sdk_defringe=False, sdk_deflicker=True, denoise=False, defringe=0, enhance=None))
    clip = type("C", (), {"rate": "30"})
    assert cli.passes(a, clip) == ([], [])
    with pytest.raises(ValueError, match="--sdk or INSV_SDK"): cli.passes(a, clip, video=True)

def test_stitch_without_sdk(monkeypatch):
    monkeypatch.delenv("INSV_SDK", raising=False)
    a = type("A", (), dict(dict.fromkeys(adjust.SLIDERS, 0), sdk=None, stitch="sdk-ai", sdk_colorplus=False, sdk_defringe=False, sdk_deflicker=False, denoise=False, defringe=0, enhance=None))
    with pytest.raises(ValueError, match="--sdk or INSV_SDK"): cli.passes(a, type("C", (), {"rate": "30"}))

def test_helper_ends_with_its_parent():
    """also when the library never comes back"""
    child = "import os, threading, time; from insv import sdknet; threading.Thread(target=sdknet._with_parent, args=[os.getppid()], daemon=True).start(); time.sleep(60)"
    parent = subprocess.Popen([sys.executable, "-c", f"import subprocess, sys, time; p = subprocess.Popen([sys.executable, '-c', {child!r}]); print(p.pid, flush=True); time.sleep(60)"], stdout=subprocess.PIPE, text=True)
    pid = int(parent.stdout.readline()); time.sleep(1); os.kill(pid, 0)
    parent.kill(); parent.wait()
    for _ in range(50):
        if not Path(f"/proc/{pid}").exists() or Path(f"/proc/{pid}/stat").read_text().split(") ")[1][0] == "Z": return
        time.sleep(.1)
    os.kill(pid, 9); pytest.fail("it lives on")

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
