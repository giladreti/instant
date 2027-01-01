# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = [
#   "torch==2.15.0", "openvino==2026.5.1", "rotary-embedding-torch==0.9.2", "einops==0.8.2", "packaging", "numpy",
#   "msvc-runtime==14.51.36231; sys_platform == 'win32'",
# ]
# [[tool.uv.index]]
# name = "cpu"
# url = "https://download.pytorch.org/whl/cpu"
# explicit = true
# [tool.uv.sources]
# torch = { index = "cpu" }
# ///
"""Fetch the network that finds the voices in a clip's sound, once, and convert it for OpenVINO: uv run tools/sound/model.py

It is TUSS, medium, by Mitsubishi Electric Research Laboratories, AGPL-3.0. Downloads 45 MB from its makers' own page, checked by SHA-256, and
keeps 27 MB in ~/.cache/instant/models (or INSTANT_MODELS). uv makes a throwaway environment for this script, with torch, of some 300 MB more;
it does not get into instant's own. The weights are a pickle, loaded with weights_only=True: numbers, no program."""
import hashlib
import importlib.util
import os
import shutil
import sys
import tempfile
import urllib.request
from pathlib import Path

if os.name == "nt":                                    # as in tools/track/models.py
    import ctypes
    for n in ("msvcp140", "msvcp140_1", "msvcp140_atomic_wait", "vcruntime140_threads"):
        ctypes.WinDLL(str(Path(sys.prefix, "Scripts", n + ".dll")))
HOME = "githubusercontent.com/{}merlresearch/unified-source-separation/f7711c1120e00669d905a4fef9c8494a0f8c9662/"
FILES = {"tuss.py": ("https://raw." + HOME.format("") + "nets/tuss.py", "ae68dadecbcf4fd2c65a115cbf33f0c5a81d8c03bfde4a6d63db903284438a0d"),
         "model.pth": ("https://media." + HOME.format("media/") + "pretrained_models/tuss.medium.2-4src/checkpoints/model.pth", "112174a8c894b008cfd676052e8a3d60c876bc2ba063c77a3a4700a257655eec")}
KINDS = "speech", "musicbg", "sfxbg"                   # it is told that all may be there; only the first is worked out to its end
FRAMES, BINS = 564, 1025                               # 6 s in steps of 512 samples; soundclean.py has the same


def fetch(folder):
    for name, (home, digest) in FILES.items():
        print("fetching", home, flush=True)
        with urllib.request.urlopen(home) as r, open(folder / name, "wb") as f:
            shutil.copyfileobj(r, f)
        if (got := hashlib.sha256((folder / name).read_bytes()).hexdigest()) != digest:
            sys.exit(f"{name} is not the file that was tested, so it is not used (SHA-256 {got})")


def network(folder):
    import torch
    spec = importlib.util.spec_from_file_location("tuss", folder / "tuss.py")
    tuss = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tuss)
    ends = lambda inner, kernel: [{"conf": {"conv1d_kernel": kernel, "conv1d_shift": 1, "dim_inner": inner}}] * 2
    block = lambda attention, inner, along: {"attention_dim": attention, "emb_dim": 64, "flash_attention": False, "frame_ffn_config": ends(inner, along), "freq_ffn_config": ends(inner, 4), "n_heads": 4, "num_groups": 8, "tf_order": "ft"}
    net = tuss.TussModel(["speech", "sfx", "sfxbg", "drums", "bass", "vocals", "other", "musicbg"], block(128, 384, 1), block(96, 256, 4), nblocks_cross_prompt_module=4, nblocks_cond_tse_module=2)
    saved = torch.load(folder / "model.pth", map_location="cpu", weights_only=True)
    net.load_state_dict({k.replace("model.", "").removeprefix("separator."): v for k, v in saved.get("state_dict", saved).items()})
    return net.eval().requires_grad_(False)


def convert(net, out):
    import numpy as np
    import openvino
    import torch

    class Masks(torch.nn.Module):
        """What net.forward does for one spectrum (1, FRAMES, BINS, 2), without complex numbers and for the voices only: (2, FRAMES, BINS), to multiply it with"""

        def __init__(self):
            super().__init__()
            self.net = net

        def forward(self, x):
            n, many = self.net, len(KINDS)
            told = [n.prompts[k].repeat(1, 1, 1, n.num_bands) for k in KINDS]
            a = torch.cat([*told, n.sos_token[None].repeat(1, 1, 1, n.num_bands), n.band_split_module.band_split(x)], 2)
            for block in n.cross_prompt_module:
                a = block(a)
            a = a[:, :, many + 1:] * a[:, :, :1]
            for block in n.cond_tse_module:
                a = block(a)
            return n.band_split_module.bandwise_decoding(a)[0, :, 0]

    with torch.no_grad():
        x = torch.randn(1, FRAMES, BINS, 2, generator=torch.Generator().manual_seed(1)) / torch.arange(1, BINS + 1)[None, None, :, None] ** .5 * 20
        want, masks = net(torch.complex(x[..., 0], x[..., 1]), [list(KINDS)])[0, 0], Masks()
        made = openvino.convert_model(masks, example_input=x)
    made.reshape([1, FRAMES, BINS, 2])
    openvino.save_model(made, out)
    m = openvino.Core().compile_model(out, "CPU")(x.numpy())[0]
    got, want = (m[0] + 1j * m[1]) * (x[0, ..., 0] + 1j * x[0, ..., 1]).numpy(), want.numpy()
    off = np.sqrt((abs(got - want) ** 2).sum() / (abs(want) ** 2).sum())
    if not off < .01:
        sys.exit(f"the network does not give the same after the conversion ({off:.3f})")


if __name__ == "__main__":
    if sys.argv[1:]:
        sys.exit(__doc__)
    kept = Path(os.environ.get("INSTANT_MODELS") or Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "instant" / "models").absolute()
    kept.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=kept, ignore_cleanup_errors=True) as d:
        fetch(Path(d))
        print("turning it into a network for this computer: a minute or two", flush=True)
        convert(network(Path(d)), Path(d) / "sound.xml")
        for n in ("sound.bin", "sound.xml"):           # the .xml last: with it, soundclean.py takes it as there
            os.replace(Path(d) / n, kept / n)
    print(f"the network is in {kept}")
