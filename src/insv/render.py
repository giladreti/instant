"""Template stitch of a clip through ffmpeg: the maps are computed here, the pixels in one program_opencl kernel."""
import json
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import alpha, color, lens, mask, mesh, meta

F = np.float32
MAP = 200, 100
KERNELS = Path(__file__).parent / "kernels"
BOTTOM = {"X5": 15., "X6": 15.}                # wider seam at the nadir, degrees


def kernels():
    return "".join((KERNELS / n).read_text() for n in ("mesa.cl", "stitch.cl"))


def params(size, cells, rotation, colour, box, map_size, src):
    """The kernel's `params` image, float32 (9, width)"""
    w, h = size
    p = np.zeros((9, max(w, h, 39)), F)
    p[:4, :w], p[4:8, :h] = mesh.axis(w, cells[0]).T, mesh.axis(h, cells[1]).T
    p[8, :39] = np.concatenate([np.ravel(rotation), colour, box, map_size, src])
    return p


def maps(uv, weight):
    """The kernel's `maps` image: the four planes of the lens map and the left lens's weight, stacked"""
    return np.concatenate([*np.moveaxis(uv, -1, 0), weight]).astype(F)


@dataclass
class Clip:
    path: Path
    meta: dict
    camera: str
    size: tuple        # of one lens's track
    rate: str
    full_range: bool
    ten_bit: bool
    frames: int

    @classmethod
    def open(cls, path):
        m = meta.read(path)
        s = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_streams", "-of", "json", str(path)],
                                      capture_output=True, text=True, check=True).stdout)["streams"]
        if len(s) < 2:
            raise NotImplementedError("both lenses in one video track")
        v = s[0]
        return cls(Path(path), m, meta.camera(m), (v["width"], v["height"]), v["r_frame_rate"], v.get("color_range") == "pc" or v["pix_fmt"].startswith("yuvj"),
                   "10" in v["pix_fmt"], int(v.get("nb_frames", 0)))


def template(clip, size):
    """(params, maps) of a template stitch without FlowState; the same for every frame"""
    L = lens.parse(meta.offset(clip.meta))
    uv = [lens.lens_map(l, i == 0, MAP, clip.size) for i, l in enumerate(L)]
    weight = alpha.weights(L, uv, mask.masks(L, clip.camera, uv), MAP, bottom=BOTTOM.get(clip.camera, 0.))
    sw, sh = clip.size
    cells = (200, 100) if max(2 * sw, sh) > 5759 else (100, 50)
    box = [int(2 * sw / size[0]), int(sh / size[1])]
    par = params(size, cells, np.eye(4), color.matrix(clip.full_range, clip.ten_bit), box, MAP, clip.size)
    return par, maps(lens.merge(*uv, sw), weight)


def _raw(path, a):
    a.astype("<f4").tofile(path)
    return ["-f", "rawvideo", "-pix_fmt", "grayf32le", "-s", f"{a.shape[1]}x{a.shape[0]}", "-i", str(path)]


def frames(clip, size, out, start=0, count=None, options=()):
    """Render `count` frames from frame `start` to `out`, an ffmpeg output such as frames/%05d.png"""
    w, h = size
    with tempfile.TemporaryDirectory(prefix="insv-") as d:
        d = Path(d)
        (d / "stitch.cl").write_text(kernels())
        par, mp = template(clip, size)
        # Only 16 bit grey can be uploaded; the SDK stores 10 bit samples there as they are, so widen and shift back.
        gray, raw = ("gray16le", "format=yuv420p16le," + "lutyuv=" + ":".join(f"{c}=floor(val/64)" for c in "yuv") + ",") if clip.ten_bit else ("gray", "")
        g = []
        for name, track in (("l", 1), ("r", 0)):      # the left lens is the second track
            sel = f"[0:v:{track}]trim=start_frame={start}" + (f":end_frame={start + count}" if count else "") + ",setpts=PTS-STARTPTS"
            g.append(sel + (",split[m0][l0];[m0]crop=16:16:0:0,format=rgba,hwupload[main];[l0]" if name == "l" else ",") + f"{raw}extractplanes=y+u+v[{name}ya][{name}ua][{name}va]")
            g += [f"[{name}{p}a]format={gray},hwupload[{name}{p}]" for p in "yuv"]
        g += ["[1:v]hwupload[params]", "[2:v]hwupload[maps]"]
        g.append(f"[main][params][maps][ly][lu][lv][ry][ru][rv]program_opencl=source={d}/stitch.cl:kernel=stitch:inputs=9:size={w}x{h},hwdownload,format=rgba[out]")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-init_hw_device", "opencl=ocl", "-filter_hw_device", "ocl", "-i", str(clip.path), *_raw(d / "params", par), *_raw(d / "maps", mp),
                        "-filter_complex", ";".join(g), "-map", "[out]", "-fps_mode", "passthrough", *options, str(out)], check=True)
