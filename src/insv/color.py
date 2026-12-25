"""YUV to RGB as the SDK sets it up (`TextureFrame::GetColorConvertMatrixOfYUV2RGB`, `GetUVOffsetOfYUV2RGB`)."""
import numpy as np

F = np.float32
BT709 = [[1, 1, 1, 0], [0, -.1873, 1.8556, 0], [1.5748, -.4681, 0, 0], [0, 0, 0, 1]]


def matrix(full_range, ten_bit, space="bt709"):
    """17 float32: the 4x4 column-major matrix and the chroma offset. 10 bit samples are stored in the low bits of 16."""
    if space != "bt709":
        raise NotImplementedError(f"colour space {space}")
    m = np.array(BT709, F)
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
