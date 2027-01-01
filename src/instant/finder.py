"""The networks of track.py, through OpenVINO: one that finds people, animals, vehicles and boats in a flat view, with outlines, one that
follows whatever it was shown, and one that tells shadows from people and may be missing. tools/track/models.py fetches and converts them
once. See docs/tracking.md."""
import json
import os
from pathlib import Path

import cv2
import numpy as np

F = np.float32
SIDE = 640                               # of the finder's view, pixels
EYE = 512                                # of the follower's
SLOTS, POINTERS = 7, 16                  # pictures the follower remembers, and shorter notes about them
MEAN, SPREAD = np.array([.485, .456, .406], F) * 255, np.array([.229, .224, .225], F) * 255


def folder():
    return Path(os.environ.get("INSTANT_MODELS") or Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "instant" / "models")


def missing():
    """What keeps the networks from running here, for people; empty if nothing does"""
    try:
        import openvino  # noqa: F401
    except ImportError:
        return "finding and tracking need OpenVINO: install instant with its extra, as in uv sync --extra track"
    if not all((folder() / n).is_file() for n in ("finder.xml", "finder.json", "encode.xml", "mark.xml", "follow.xml", "remember.xml")):
        return f"finding and tracking need their networks, and {folder()} does not have them. Fetch them once with: uv run tools/track/models.py"
    return ""


class Networks:
    """Loads each when it is first used, on the GPU where there is one. INSTANT_TRACK_DEVICE=CPU keeps them off it."""

    def __init__(self, device=None):
        if why := missing():
            raise ValueError(why)
        import openvino
        self.core, self.loaded = openvino.Core(), {}
        device = device or os.environ.get("INSTANT_TRACK_DEVICE")
        self.device = device or ("GPU" if any(d.startswith("GPU") for d in self.core.available_devices) else "CPU")
        self.core.set_property({"CACHE_DIR": str(folder() / "compiled")})
        self.names = json.loads((folder() / "finder.json").read_text())

    def __call__(self, name, *inputs):
        if name not in self.loaded:
            more = {"INFERENCE_NUM_THREADS": 4} if self.device == "CPU" else {}
            self.loaded[name] = self.core.compile_model(str(folder() / f"{name}.xml"), self.device, {"PERFORMANCE_HINT": "LATENCY", **more}).create_infer_request()
        r = self.loaded[name]
        r.infer(list(inputs))
        return [r.get_output_tensor(i).data.copy() for i in range(len(r.model_outputs))]

    # --- the finder

    def find(self, picture, floor=.1):
        """[(name, score, (x0, y0, x1, y1), outline), ...], surest first, in pixels of an RGB picture of SIDE x SIDE. outline: (n, 2), or None"""
        raw, proto = self("finder", np.ascontiguousarray(picture.transpose(2, 0, 1)[None], F) / 255)
        return boxes(raw[0], proto[0], self.names, floor)

    # --- the one that knows pictures and words

    def like_shadow(self, picture):
        """How much more a square RGB picture is like "a shadow on the ground" than like "a person"; above 0 more. None without that network"""
        if not (folder() / "words.xml").is_file():
            return None
        small = cv2.resize(picture, (224, 224), interpolation=cv2.INTER_AREA).astype(F) / 127.5 - 1
        return float(self("words", small.transpose(2, 0, 1)[None])[0][0])

    # --- the follower

    def encode(self, picture):
        """What the follower sees in an RGB picture of EYE x EYE"""
        return self("encode", ((picture.astype(F) - MEAN) / SPREAD).transpose(2, 0, 1)[None])

    def mark(self, seen, points=(), box=None, before=None):
        """points: (x, y, whether it is on the thing). before: a mask to improve. Gives three (masks 128x128 above 0 inside, how good each is,
        whether there is anything, notes)"""
        p = [((x, y), int(on)) for x, y, on in points] + ([(box[:2], 2), (box[2:], 3)] if box is not None else [((0, 0), -1)])
        return self("mark", *seen, np.array([[[q for q, _ in p]]], F), np.array([[[k for _, k in p]]], np.int32),
                    np.zeros((1, 1, EYE // 4, EYE // 4), F) if before is None else before[None, None].astype(F), np.array([before is not None], F))

    def follow(self, seen, memory):
        return self("follow", *seen, *memory)

    def remember(self, seen, mask, there, marked=False):
        """A picture and what the thing was in it, for later"""
        return self("remember", seen[0], mask[None, None].astype(F), np.array([there], F), np.array([marked], F))[0]


def boxes(raw, proto, names, floor, most=60, overlap=.6):
    n = len(names)
    scores = raw[4:4 + n]
    kind, top = scores.argmax(0), scores.max(0)
    k = np.nonzero(top >= floor)[0]
    k = k[np.argsort(-top[k], kind="stable")][:400]
    x, y, w, h = raw[:4, k]
    b = np.stack([x - w / 2, y - h / 2, x + w / 2, y + h / 2], -1)
    alive, out = np.ones(len(k), bool), []
    for i in range(len(k)):
        if not alive[i]:
            continue
        out.append((names[kind[k[i]]], float(top[k[i]]), b[i], _outline(raw[4 + n:, k[i]], proto, b[i])))
        if len(out) == most:
            break
        alive &= share(b[i], b) < overlap              # one thing gets many boxes, also under several names
    return out


def share(a, b):
    """Common area over the area of both, of a box and boxes"""
    both = np.clip(np.minimum(a[2:], b[..., 2:]) - np.maximum(a[:2], b[..., :2]), 0, None).prod(-1)
    return both / ((a[2:] - a[:2]).prod() + (b[..., 2:] - b[..., :2]).prod(-1) - both + 1e-9)


def _outline(numbers, proto, box):
    """The network's mask inside the box: its numbers times the view's prototypes, a quarter of its size"""
    k = SIDE / proto.shape[1]
    x0, y0 = np.clip(np.floor(box[:2] / k).astype(int) - 1, 0, proto.shape[1])
    x1, y1 = np.clip(np.ceil(box[2:] / k).astype(int) + 1, 0, proto.shape[1])
    if x1 - x0 < 2 or y1 - y0 < 2:
        return None
    line = trace(np.tensordot(numbers, proto[:, y0:y1, x0:x1], 1), 4 if max(x1 - x0, y1 - y0) <= 48 else 2)
    return None if line is None else np.clip((line + (x0, y0)) * k, (box[0], box[1]), (box[2], box[3]))


def pieces(mask, times=2, most=48):
    """The borders of the pieces above 0, the largest first, each (n, 2) in the mask's pixels"""
    big = cv2.resize(mask.astype(F), None, fx=times, fy=times, interpolation=cv2.INTER_LINEAR)
    lines = cv2.findContours((big > 0).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
    out = []
    for line in sorted((v for v in lines if cv2.contourArea(v) >= 6), key=cv2.contourArea, reverse=True):
        near, fine = .6, line
        while len(fine) > most:
            fine, near = cv2.approxPolyDP(line, near, True), near * 1.5
        if len(fine) >= 3:
            out.append((fine[:, 0] + .5) / times)
    return out


def trace(mask, times=2, most=48):
    """The border of the largest piece, or None"""
    return next(iter(pieces(mask, times, most)), None)
