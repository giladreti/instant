"""Without the SDK, or with something else in its place, there is a clear error"""
import pytest
from insv import cli, sdknet

def fake(d):
    for f in (sdknet.LIBRARY, *("bin/models/" + m for m in (sdknet.COLORPLUS, sdknet.DEFRINGE, sdknet.DEFRINGE_AIR))):
        (d / f).parent.mkdir(parents=True, exist_ok=True); (d / f).write_bytes(b"x")
    return d

def test_no_folder(monkeypatch, tmp_path):
    monkeypatch.delenv("INSV_SDK", raising=False)
    with pytest.raises(ValueError, match="--sdk or INSV_SDK"): sdknet.folder()
    with pytest.raises(ValueError, match="no lib/libMediaSDK.so"): sdknet.folder(tmp_path)

def test_not_the_library(tmp_path):
    for make in (sdknet.Colorplus, lambda f: sdknet.Defringe(f, (1024, 512))):
        with pytest.raises(ValueError, match="stopped: .*libMediaSDK.so"): make(sdknet.folder(fake(tmp_path)))
