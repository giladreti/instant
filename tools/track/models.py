# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = [
#   "torch==2.15.0", "torchvision", "transformers==5.10.1", "ultralytics==8.4.230", "openvino==2026.5.1", "onnx", "safetensors", "timm",
#   "msvc-runtime==14.51.36231; sys_platform == 'win32'",
#   "clip @ https://github.com/ultralytics/CLIP/archive/7ffa84b3bfa40c42ecc1c77147a855e69cb2dd40.zip",
# ]
# [[tool.uv.index]]
# name = "cpu"
# url = "https://download.pytorch.org/whl/cpu"
# explicit = true
# [tool.uv.sources]
# torch = { index = "cpu" }
# torchvision = { index = "cpu" }
# ///
"""Fetch the networks of instant find and instant track once and convert them for OpenVINO: uv run tools/track/models.py [people] [words]

Downloads 2 GB from the makers' own pages, checked by SHA-256, and keeps about 300 MB in ~/.cache/instant/models (or INSTANT_MODELS).
With "words" only the network that tells shadows from people: 1.5 GB, of which 190 MB stay. With "people" all but that one. uv makes a
throwaway environment for this script; torch and the rest do not get into instant's own. Weights that are pickles are loaded with
weights_only=True, so that they can bring numbers and known layers but no program."""
import hashlib
import importlib
import json
import os
import shutil
import sys
import tempfile
import urllib.request
from pathlib import Path

os.environ.update(YOLO_AUTOINSTALL="false", YOLO_VERBOSE="false")
if os.name == "nt":                                    # torch and OpenVINO need Microsoft's C++ runtime, which a fresh Windows lacks; once loaded, they find it
    import ctypes
    for n in ("msvcp140", "msvcp140_1", "msvcp140_atomic_wait", "vcruntime140_threads"):
        ctypes.WinDLL(str(Path(sys.prefix, "Scripts", n + ".dll")))
NAMES = ["person", "bicycle", "car", "motorcycle", "bus", "truck", "boat", "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe",
         "dolphin", "whale", "airplane", "kite", "sea stack", "rock in the sea", "island", "mountain peak"]
SAM = "https://huggingface.co/facebook/sam2.1-hiera-tiny/resolve/main/"
ULTRA = "https://github.com/ultralytics/assets/releases/download/v8.4.0/"
FILES = {"model.safetensors": (SAM, "48c14467e5cf9e51870511feb72c89688e82dd74523142c0538b663e193ac2a7"),                    # SAM 2.1 tiny, Meta, Apache-2.0
         "config.json": (SAM, "860aff9751b139d83a4ad7df1e5535416fded533e0ead02625edbefcb9953cce"),
         "yoloe-26s-seg.pt": (ULTRA, "48f24206bc8680d60cbbfa296b0140da849669b9515058b72f5a945142df0654"),                   # YOLOE-26s, Ultralytics, AGPL-3.0
         "mobileclip2_b.ts": (ULTRA, "35d7f213e4d75f38514e4656ad3cb91158bd33e3805d8ac349f23b186f66982f")}                   # its text encoder, Apple's MobileCLIP2
SIGLIP = "https://huggingface.co/google/siglip2-base-patch16-224/resolve/main/"                                              # SigLIP 2, Google, Apache-2.0
WORDS = {"model.safetensors": (SIGLIP, "612923381c76ec5a9bed335d1c48827e3f2e506ac31b044b63b2031fadee6a0b"),
         "tokenizer.json": (SIGLIP, "cb9140fae3ac5122c972d37adf83e1248471a38147ad76f8215c8872c6fd8322")}
PERSON = ["a photo of a person", "a photo of a hiker", "a photo of a person in dark clothes", "a photo of a person seen from behind", "a photo of people outdoors"]
SHADOW = ["a photo of a shadow", "a photo of the shadow of a person on the ground", "a shadow cast on the ground", "a photo of a person's shadow on rocks and dirt",
          "a dark shadow on a path"]
SIDE, GRID, SLOTS, POINTERS = 512, 32, 7, 16                       # finder.py has the same


def fetch(folder, files):
    """The files, from an earlier run or from look360's cache where they are"""
    for name, (home, digest) in files.items():
        to = folder / name
        for old in (KEPT / name, Path.home() / ".cache/look360/models" / name):
            if not to.exists() and old.is_file() and hashlib.sha256(old.read_bytes()).hexdigest() == digest:
                shutil.copy(old, to)
        if not to.exists():
            print("fetching", home + name, flush=True)
            with urllib.request.urlopen(home + name) as r, open(to, "wb") as f:
                shutil.copyfileobj(r, f)
        if (got := hashlib.sha256(to.read_bytes()).hexdigest()) != digest:
            sys.exit(f"{name} is not the file that was tested, so it is not used (SHA-256 {got})")


# --- the finder

def finder(work, out):
    import torch
    from torch.serialization import get_unsafe_globals_in_checkpoint, safe_globals
    load = torch.load

    def careful(f, *a, **k):
        """Only layers of torch and ultralytics"""
        known = []
        for name in get_unsafe_globals_in_checkpoint(f):
            module, cls = name.rsplit(".", 1)
            if not name.startswith(("torch.nn.modules.", "ultralytics.nn.")):
                raise ValueError(f"{f} brings {name}")
            known.append(getattr(importlib.import_module(module), cls))
        with safe_globals(known):
            return load(f, *a, **{**k, "weights_only": True})
    torch.load = careful
    import openvino
    import ultralytics.nn.tasks
    from ultralytics import YOLOE
    os.chdir(work)                                                 # it looks for its text encoder there
    model = YOLOE("yoloe-26s-seg.pt")
    model.set_classes(NAMES, model.get_text_pe(NAMES))
    net = openvino.Core().read_model(model.export(format="onnx", imgsz=640, dynamic=True, simplify=False, verbose=False))
    net.reshape([1, 3, 640, 640])
    openvino.save_model(net, out / "finder.xml")
    (out / "finder.json").write_text(json.dumps(NAMES))


# --- the one that knows pictures and words: SigLIP 2, of which only the half for pictures is kept, and what the other half makes of the sentences above

def words(work, out):
    import openvino
    import torch
    from safetensors.torch import load_file
    from tokenizers import Tokenizer
    from transformers import SiglipConfig, SiglipModel
    m = SiglipModel(SiglipConfig(text_config={"vocab_size": 256000})).eval().requires_grad_(False)
    m.load_state_dict(load_file(work / "model.safetensors"))
    read = Tokenizer.from_file(str(work / "tokenizer.json"))                   # brings its own filling up to 64
    said = m.text_model(input_ids=torch.tensor([read.encode(t).ids for t in PERSON + SHADOW])).pooler_output

    class Shadow(torch.nn.Module):
        """How much more a picture is like the likeliest sentence about a shadow than like the likeliest one about a person"""

        def __init__(self):
            super().__init__()
            self.see = m.vision_model
            self.register_buffer("said", (said / said.norm(dim=-1, keepdim=True)).T * m.logit_scale.exp())

        def forward(self, picture):
            seen = self.see(pixel_values=picture).pooler_output
            like = seen / seen.norm(dim=-1, keepdim=True) @ self.said
            return like[:, len(PERSON):].amax(-1) - like[:, :len(PERSON)].amax(-1)

    net = openvino.convert_model(Shadow().eval(), example_input=torch.rand(1, 3, 224, 224))
    net.reshape([1, 3, 224, 224])
    openvino.save_model(net, out / "words.xml")


# --- the follower: SAM 2.1 in four parts, for views of 512 pixels and with room for a fixed number of memories

def follower(work, out):
    import numpy as np
    import openvino
    import torch
    from safetensors.torch import load_file
    from torch.nn import functional as F
    from transformers import AutoConfig
    from transformers.models.sam2_video import modeling_sam2_video as sam
    hidden = [None]                                                # what the memory's attention must not look at: slots without anything in them

    def attention(module, query, key, value, attention_mask, dropout=0., scaling=1., **_):
        a = query @ key.transpose(-1, -2) * scaling
        if hidden[0] is not None and key.shape[-2] == hidden[0].shape[-1]:
            a = a + hidden[0]
        return (a.softmax(-1) @ value).transpose(1, 2).contiguous(), None
    sam.eager_attention_forward = attention
    c = AutoConfig.from_pretrained(work)
    c.image_size = c.prompt_encoder_config.image_size = SIDE
    c.memory_attention_rope_feat_sizes = [GRID, GRID]
    c.vision_config.backbone_feature_sizes = sizes = [[4 * GRID] * 2, [2 * GRID] * 2, [GRID] * 2]
    c.vision_config.backbone_config.image_size = [SIDE, SIDE]
    m = sam.Sam2VideoModel._from_config(c, attn_implementation="eager").eval().requires_grad_(False)
    m.load_state_dict(load_file(work / "model.safetensors"))
    where = {}

    def draw(seen, s1, s0, points, labels, before=None, had=None):
        """(three masks, how good each is, whether there is anything, a note for each)"""
        sparse = m.prompt_encoder._embed_points(points, labels, pad=False)
        dense = m.prompt_encoder.no_mask_embed.weight.reshape(1, -1, 1, 1).expand(1, -1, GRID, GRID)
        if had is not None:
            dense = had * m.prompt_encoder.mask_embed(before) + (1 - had) * dense
        masks, good, tokens, there = m.mask_decoder(image_embeddings=seen, image_positional_embeddings=m.get_image_wide_positional_embeddings(), sparse_prompt_embeddings=sparse,
                                                    dense_prompt_embeddings=dense, multimask_output=True, high_resolution_features=[s0, s1])[:4]
        on = (there.reshape(1, 1) > 0).float()
        return masks[0, 0], good.reshape(3), there.reshape(1), on * m.object_pointer_proj(tokens[:, 0])[0] + (1 - on) * m.no_object_pointer

    class Encode(torch.nn.Module):
        def forward(self, picture):
            maps = m.get_image_features(picture, return_dict=True).fpn_hidden_states
            return tuple(x.permute(1, 2, 0).reshape(1, -1, *s) for x, s in zip(maps[::-1], sizes[::-1]))

    class Mark(torch.nn.Module):
        def forward(self, seen, s1, s0, points, labels, before, had):
            return draw(seen + m.no_memory_embedding.reshape(1, -1, 1, 1), s1, s0, points, labels, before, had)

    class Remember(torch.nn.Module):
        def forward(self, seen, mask, there, marked):
            big = F.interpolate(mask, size=(SIDE, SIDE), mode="bilinear", align_corners=False)
            big = marked * (big > 0).float() + (1 - marked) * torch.sigmoid(big)
            a, place = m.memory_encoder(seen, big * c.sigmoid_scale_for_mem_enc + c.sigmoid_bias_for_mem_enc)
            a = a + (there <= 0).float().reshape(1, 1, 1, 1) * m.occlusion_spatial_embedding_parameter[..., None, None]
            where["memory"] = place.flatten(2).permute(0, 2, 1).detach()
            return a.flatten(2).permute(0, 2, 1)[0]

    class Follow(torch.nn.Module):
        def forward(self, seen, s1, s0, memory, when, have, notes, ago, known):
            n = POINTERS * 4                                       # a note is four words of memory
            place = (where["memory"] + m.memory_temporal_positional_encoding[:, 0, 0][when.long()][:, None]).reshape(-1, 1, 64)
            age = m.temporal_positional_encoding_projection_layer(sam.get_1d_sine_pe(ago / (POINTERS - 1), dim=256))
            hidden[0] = ((1 - torch.cat([have[:, None].expand(-1, GRID * GRID).reshape(-1), known[:, None].expand(-1, 4).reshape(-1)])) * -1e4).reshape(1, 1, 1, -1)
            x = m.memory_attention(current_vision_features=seen.flatten(2).permute(2, 0, 1), current_vision_position_embeddings=where["picture"],
                                   memory=torch.cat([memory.reshape(-1, 1, 64), notes.reshape(-1, 1, 64)]),
                                   memory_posision_embeddings=torch.cat([place, age[:, None].expand(-1, 4, -1).reshape(-1, 1, 64)]), num_object_pointer_tokens=n)
            hidden[0] = None
            return draw(x.reshape(1, GRID * GRID, 256).permute(0, 2, 1).reshape(1, 256, GRID, GRID), s1, s0, torch.zeros(1, 1, 2, 2), -torch.ones(1, 1, 2, dtype=torch.int32))

    def save(name, module, example, free={}):
        """free: input -> its shape, where that is not always the example's"""
        want = module(*example)
        net = openvino.convert_model(module, example_input=example)
        for i, (p, e) in enumerate(zip(net.inputs, example)):
            p.get_node().set_partial_shape(openvino.PartialShape(free.get(i, list(e.shape))))
        net.validate_nodes_and_infer_types()
        openvino.save_model(net, out / f"{name}.xml")
        got = openvino.Core().compile_model(out / f"{name}.xml", "CPU", {"INFERENCE_PRECISION_HINT": "f32"})([e.numpy() for e in example])
        for a, b in zip(want if isinstance(want, tuple) else (want,), got.values()):
            if np.abs(a.numpy() - b).max() > .02 * max(1., float(a.abs().max())):
                sys.exit(f"{name} does not give the same after the conversion")
        return want

    with torch.no_grad():
        picture = torch.randn(1, 3, SIDE, SIDE)
        where["picture"] = m.get_image_features(picture, return_dict=True).fpn_position_encoding[-1].detach()
        seen = save("encode", Encode(), (picture,))
        for had in (0., 1.):                                       # checked with another number of points, too
            points = torch.rand(1, 1, 3 + int(had), 2) * SIDE, torch.tensor([[[1, 2, 3, 0][:3 + int(had)]]], dtype=torch.int32)
            masks, _, there, notes = save("mark", Mark(), (*seen, *points, torch.randn(1, 1, 4 * GRID, 4 * GRID) * 5, torch.tensor([had])), {3: [1, 1, -1, 2], 4: [1, 1, -1]})
        memory = save("remember", Remember(), (seen[0], masks[None, :1], there, torch.ones(1)))
        save("follow", Follow(), (*seen, memory[None].repeat(SLOTS, 1, 1), torch.tensor([6, 0, 1, 2, 3, 4, 5]), torch.ones(SLOTS), notes[:1].repeat(POINTERS, 1),
                                  torch.arange(POINTERS).float(), torch.ones(POINTERS)))


KEPT = Path(os.environ.get("INSTANT_MODELS") or Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "instant" / "models").absolute()

def make(name):
    with tempfile.TemporaryDirectory(dir=KEPT, ignore_cleanup_errors=True) as d:
        work, out = Path(d) / "work", Path(d) / "out"
        work.mkdir(), out.mkdir()
        fetch(work, FILES if name == "people" else WORDS)
        print("turning them into networks for this computer: some minutes, without a word", flush=True)
        for step in (follower, finder) if name == "people" else (words,):
            step(work, out)
        os.chdir(KEPT)                                            # Windows deletes no folder that somebody stands in
        for f in out.iterdir():
            os.replace(f, KEPT / f.name)


if __name__ == "__main__":
    KEPT.mkdir(parents=True, exist_ok=True)
    wanted = sys.argv[1:] or ["people", "words"]
    if set(wanted) - {"people", "words"}:
        sys.exit(__doc__)
    for n in wanted:                                              # one after the other, so that the first are there should the second fail
        make(n)
    print(f"the networks are in {KEPT}")
