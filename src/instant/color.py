"""YUV to RGB as the SDK sets it up (`TextureFrame::GetColorConvertMatrixOfYUV2RGB`, `GetUVOffsetOfYUV2RGB`)."""
from pathlib import Path

import numpy as np

F = np.float32
YUV2RGB = {"bt601": [[1, 1, 1, 0], [0, -.344, 1.772, 0], [1.402, -.714, 0, 0], [0, 0, 0, 1]],
           "bt709": [[1, 1, 1, 0], [0, -.1873, 1.8556, 0], [1.5748, -.4681, 0, 0], [0, 0, 0, 1]],
           "bt2020": [[1, 1, 1, 0], [0, -.164553, 1.8814, 0], [1.4746, -.571353, 0, 0], [0, 0, 0, 1]]}
# ins::TkColorSpace and its primaries as a matrix to BT.709's, column major (ins::GetColorSpaceConvertMatrix)
NONE, SRGB, BT709, P3, HLG, P3PQ = 0, 1, 3, 4, 5, 8
SAME = [1, 0, 0, 0, 1, 0, 0, 0, 1]
FROM_P3 = [1.22494018, -.0420569479, -.0196375567, -.224940181, 1.04205716, -.0786360726, 5.96046448e-08, -1.49011612e-08, 1.09827363]
FROM_2020 = [1.66049111, -.124550462, -.0181507617, -.58764118, 1.1329, -.100578919, -.0728498697, -.00834940746, 1.11872983]
TO_BT709 = {SRGB: SAME, P3: FROM_P3, P3PQ: FROM_P3, HLG: FROM_2020}


def space(matrix, primaries, transfer):
    """From ffprobe's names to (key of YUV2RGB, TkColorSpace), as `ins::CreateTkColorSpaceWithParams` sorts them"""
    if matrix == "bt709":
        return "bt709", SRGB if (primaries, transfer) == ("bt709", "iec61966-2-1") else BT709
    if matrix == "bt2020nc":
        return "bt2020", P3PQ if (primaries, transfer) == ("smpte432", "smpte2084") else HLG
    return "bt601", P3 if primaries == "smpte432" else NONE


def again(matrix):
    """The TkColorSpace a video's picture has after its way through YUV, whatever it was converted to: only the matrix is kept"""
    return HLG if matrix == "bt2020" else BT709


def passes(source):
    """The pass after the stitch that turns a picture in the TkColorSpace `source` into BT.709; none if it is that already"""
    def convert(size, ten, ten_in=False):
        kernels = Path(__file__).parent / "kernels"
        matrix = ", ".join(float(F(v)).hex() + "f" for v in TO_BT709[source])
        text = f"#define TEN {int(ten)}\n#define TEN_IN {int(ten_in)}\n#define FROM {source}\n#define MATRIX {{{matrix}}}\n"
        return text + (kernels / "mesa.cl").read_text() + (kernels / "space.cl").read_text(), [("space", ("in",), "out", size)]
    return [convert] if source in TO_BT709 else []


def matrix(full_range, ten_bit, space="bt709"):
    """17 float32: the 4x4 column-major matrix and the chroma offset. 10 bit samples are stored in the low bits of 16."""
    m = np.array(YUV2RGB[space], F)
    if not full_range:
        y, c = (F(1023 / 876), F(1023 / 896)) if ten_bit else (F(1.1643835306167603), F(1.1383928060531616))
        black = F(-0.07305935770273209) if ten_bit else F(-0.07305936515331268)
        m[3] += m[0] * black
        m[0] *= y
        m[1:3] *= c
    if ten_bit:
        m[:3] *= F(64)
    off = np.array([0x3C002008 if ten_bit else 0x3F008081], np.uint32).view(F)
    return np.append(m.ravel(), off).astype(F)


# rows y, u, v of RGB to YUV (arvrender::kRGBToYUVMatrix_*)
RGB2YUV = {"bt601": [[.299, .587, .114], [-.16874, -.33126, .5], [.5, -.41869, -.08131]],
           "bt709": [[.2126, .7152, .0722], [-.1146, -.3854, .5], [.5, -.4542, -.0458]],
           "bt2020": [[.2627, .678, .0593], [-.13963, -.36037, .5], [.5, -.459786, -.040214]]}


def encoded(space):
    """The matrix a video is encoded with when the clip has that of `space`"""
    return "bt709" if space == "bt709" else "bt601"


def tag(space):
    """ffmpeg's name for `encoded`"""
    return "bt709" if space == "bt709" else "smpte170m"


def to_yuv(full_range, ten_bit, space="bt709"):
    """12 float32: a row of factors and an offset for each of y, u and v"""
    top = 1023 if ten_bit else 255
    m = np.zeros((3, 4), F)
    m[:, :3] = np.array(RGB2YUV[space], F)
    if not full_range:
        m[0, :3] *= F(219 * (top + 1) / 256 / top)
        m[1:, :3] *= F(224 * (top + 1) / 256 / top)
        m[0, 3] = F((top + 1) / 16 / top)
    m[1:, 3] = F((top + 1) / 2 / top)
    return m.ravel()


def back(full_range, ten_bit, space="bt709"):
    """`matrix` for samples in the high bits of 16, as the export stores them between its passes"""
    if not ten_bit:
        return matrix(full_range, False, space)
    m = matrix(full_range, True, space)
    m[:12] /= F(64)
    m[16] = F(512 / 1023)
    return m
