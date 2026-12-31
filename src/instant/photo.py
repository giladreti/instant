"""Stitching a photo (.insp): one JPEG with both lenses side by side, left first (ins::ImageStitcherImp)."""
import contextlib
import itertools
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from . import chip, coolingshell, defringe, fusion as fuser, jpeg, meta, parallax, photodenoise, picture as pictures, programs, render

F = np.float32


@dataclass
class Photo:
    """What render.Clip is for a video"""
    path: Path
    meta: dict
    camera: str
    size: tuple        # of one lens
    rate = "1/1"
    full_range = True
    ten_bit = False
    frames = 1
    space = "bt709", 3          # not used: the picture is RGB already
    photo = True
    accessory = 0
    lateral = None              # as in render.Clip

    @classmethod
    def open(cls, path):
        try:
            w, h = jpeg.size(Path(path).read_bytes())
            m = meta.read(path)
        except (ValueError, KeyError, IndexError) as e:
            raise ValueError(f"{Path(path).name} is not a photo from an Insta360 camera: {e}") from None
        return cls(Path(path), m, meta.camera(m), (w // 2, h))

    def tables(self, size, picture, stabilise=True, stitch="optflow", look=None, fuse=False, shell=False):
        """(params, maps) of the kernel"""
        t = render.Template(self, size, stabilise, look=look, shell=shell)
        uv, rotation = t.geometry(0)
        gray, field = cv2.cvtColor(picture, cv2.COLOR_RGB2GRAY), None
        if stitch == "parallax":
            field = parallax.of(t).frame(uv, [gray[:, :self.size[0]], gray[:, self.size[0]:]])
        elif render.STITCH[stitch]:
            half = [np.dstack([np.where(m[..., 2] > 0, m[..., 0] * F(.5) + F(.5 * i), F(-1)), m[..., 1]]) for i, m in enumerate(uv)]
            with contextlib.closing(render.STITCH[stitch](t.lenses, self.camera, t.uv, photo=True, shell=shell)) as seam:
                moved = seam.frame(half, [gray, gray])
            uv = [np.dstack([a[..., 0] * F(2) - F(i), a[..., 1], m[..., 2]]) for i, (a, m) in enumerate(zip(moved, uv))]
        gains = None
        if fuse:
            table = t.merge(uv) if field is None else parallax.coarse(t.merge(uv), field)
            gains = fuser.Fusion(self.camera, False, True).frame([table[..., :2], table[..., 2:]], [picture, picture])
        p, maps = t.tables(uv, rotation, gains=gains, field=field)
        p[8, 16:33], p[8, 37] = 0, 2 * self.size[0]                        # no colour matrix; the size is that of the whole picture
        return p, maps

    def stitch(self, size, stabilise=True, stitch="optflow", passes=(), look=None, fusion=False, denoise=False, shell=False, sdk=None):
        """The stitched picture, uint8 (h, w, 3), RGB. fusion, passes, look, shell: as in render.frames. denoise: see photodenoise.denoise, also for sdk"""
        data = self.path.read_bytes()
        picture = jpeg.decode(data)
        if self.lateral is not None:
            picture = defringe.in_photo(self, picture, self.lateral)
        tables = self.tables(size, picture, stabilise, stitch, look, fusion, coolingshell.on(self, shell))
        out = self._drawn(picture, tables, size, passes, look)
        if out is None:
            out = self._by_ffmpeg(picture, tables, size, passes, look)
        return photodenoise.denoise(out, self.camera, data, sdk) if denoise else out

    def _drawn(self, picture, tables, size, passes, look):
        """In our own process, or None"""
        if not chip.wanted():
            return None
        (w, h), text = size, render.kernels(flat=look is not None) + (render.KERNELS / "photo.cl").read_text()
        steps, tables = [chip.Step(text, "photo", ["in", "params", "maps"], "rgb", size, "rgba")], [(n, np.ascontiguousarray(a, "<f4")) for n, a in zip(("params", "maps"), tables)]
        try:
            render._more(steps, [render._own(p, size, False, "rgba") for p in passes], "rgb")
        except NotImplementedError:
            chip.left("not everything that is on can be done there")
            return None
        out = chip.one(cv2.cvtColor(picture, cv2.COLOR_RGB2RGBA), render._named_out(steps), tables)
        return out and out[0].reshape(h, w, 4)[..., :3]

    def _by_ffmpeg(self, picture, tables, size, passes, look):
        (w, h), (sh, sw) = size, picture.shape[:2]
        with tempfile.TemporaryDirectory(prefix="instant-") as d, contextlib.ExitStack() as ends:
            d = Path(d)
            program = programs.file(d, "photo", render.kernels(flat=look is not None) + (render.KERNELS / "photo.cl").read_text())
            for name, a in zip(("params", "maps"), tables):
                a.astype("<f4").tofile(d / name)
            cv2.cvtColor(picture, cv2.COLOR_RGB2RGBA).tofile(d / "picture")
            chain, taps = render._chain(d, [p(size, False) for p in passes], size, "rgba")
            for t in taps:
                ends.callback(t.close)
            g = [f"[0:v]format=rgba,hwupload[p];[1:v]hwupload[a];[2:v]hwupload[b];[p][a][b]program_opencl=source={program}:kernel=photo:inputs=3:size={w}x{h}[rgb]",
                 *chain, "[passed]hwdownload,format=rgba[out]"]
            cmd = ["ffmpeg", "-v", "error", "-y", "-init_hw_device", "opencl=ocl", "-filter_hw_device", "ocl", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{sw}x{sh}", "-i", str(d / "picture"),
                   *render._raw(d / "params", tables[0].shape), *render._raw(d / "maps", tables[1].shape), *itertools.chain(*(t.input() for t in taps)),
                   "-filter_complex", ";".join(g), *itertools.chain(*(t.output() for t in taps)), "-map", "[out]", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgba", "-"]
            with subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE) as p:
                for t in taps:
                    t.follow(p, render._Pipe, 1)
                out = p.stdout.read()
            if error := next((t.error for t in taps if t.error), None):
                raise error
            if p.returncode:
                raise subprocess.CalledProcessError(p.returncode, "ffmpeg")
        return np.frombuffer(out, np.uint8).reshape(h, w, 4)[..., :3]

    def save(self, size, out, *how):
        """Written as the SDK does: by OpenCV, JPEG with quality 100; the ending of `out` chooses the format"""
        quality = [cv2.IMWRITE_JPEG_QUALITY, 100] if Path(out).suffix.lower() in (".jpg", ".jpeg") else []
        pictures.write(out, self.stitch(size, *how)[..., ::-1], quality)
