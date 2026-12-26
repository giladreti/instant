"""Stitching a photo (.insp): one JPEG with both lenses side by side, left first (ins::ImageStitcherImp)."""
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from . import coolingshell, fusion as fuser, jpeg, meta, render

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
        if render.STITCH[stitch]:
            gray = cv2.cvtColor(picture, cv2.COLOR_RGB2GRAY)
            half = [np.dstack([np.where(m[..., 2] > 0, m[..., 0] * F(.5) + F(.5 * i), F(-1)), m[..., 1]]) for i, m in enumerate(uv)]
            moved = render.STITCH[stitch](t.lenses, self.camera, t.uv, photo=True, shell=shell).frame(half, [gray, gray])
            uv = [np.dstack([a[..., 0] * F(2) - F(i), a[..., 1], m[..., 2]]) for i, (a, m) in enumerate(zip(moved, uv))]
        gains = None
        if fuse:
            table = t.merge(uv)
            gains = fuser.Fusion(self.camera, False, True).frame([table[..., :2], table[..., 2:]], [picture, picture])
        p, maps = t.tables(uv, rotation, gains=gains)
        p[8, 16:33], p[8, 37] = 0, 2 * self.size[0]                        # no colour matrix; the size is that of the whole picture
        return p, maps

    def stitch(self, size, stabilise=True, stitch="optflow", passes=(), look=None, fusion=False, denoise=False, shell=False):
        """The stitched picture, uint8 (h, w, 3), RGB. fusion, passes, look, shell: as in render.frames"""
        if denoise:
            raise ValueError("photos cannot be denoised: the SDK does it with a neural network whose file is encrypted")
        picture = jpeg.decode(self.path.read_bytes())
        tables = self.tables(size, picture, stabilise, stitch, look, fusion, coolingshell.on(self, shell))
        (w, h), (sh, sw) = size, picture.shape[:2]
        with tempfile.TemporaryDirectory(prefix="insv-") as d:
            d = Path(d)
            (d / "photo.cl").write_text(render.kernels(flat=look is not None) + (render.KERNELS / "photo.cl").read_text())
            for name, a in zip(("params", "maps"), tables):
                a.astype("<f4").tofile(d / name)
            g = [f"[0:v]format=rgba,hwupload[p];[1:v]hwupload[a];[2:v]hwupload[b];[p][a][b]program_opencl=source={d}/photo.cl:kernel=photo:inputs=3:size={w}x{h}[rgb]",
                 *render._chain(d, [p(size, False) for p in passes]), "[passed]hwdownload,format=rgba"]
            cmd = ["ffmpeg", "-v", "error", "-init_hw_device", "opencl=ocl", "-filter_hw_device", "ocl", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{sw}x{sh}", "-i", "-",
                   *render._raw(d / "params", tables[0].shape), *render._raw(d / "maps", tables[1].shape), "-filter_complex", ";".join(g), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgba", "-"]
            out = subprocess.run(cmd, input=cv2.cvtColor(picture, cv2.COLOR_RGB2RGBA).tobytes(), stdout=subprocess.PIPE, check=True).stdout
        return np.frombuffer(out, np.uint8).reshape(h, w, 4)[..., :3]

    def save(self, size, out, *how):
        """Written as the SDK does: by OpenCV, JPEG with quality 100; the ending of `out` chooses the format"""
        quality = [cv2.IMWRITE_JPEG_QUALITY, 100] if Path(out).suffix.lower() in (".jpg", ".jpeg") else []
        if not cv2.imwrite(str(out), self.stitch(size, *how)[..., ::-1], quality):
            raise ValueError(f"could not write {out}")
