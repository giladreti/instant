"""Metadata at the end of an .insv file. Field numbers are those of the SDK's extra_info.proto (ExtraMetadata)."""
import struct
from .lens import crop

MAGIC = b"8db42d694ccc418790edff439fe026bf"
METADATA, GYRO, EXPOSURE, EXPOSURE2, EDIT = 1, 3, 4, 12, 128
FIELDS = {1: "serial_number", 2: "camera_type", 3: "fw_version", 5: "offset", 7: "creation_time", 10: "total_time", 12: "orientation",
          17: "original_offset", 20: "frame_rate", 24: "first_frame_timestamp", 25: "rolling_shutter_time", 26: "file_group_info", 27: "window_crop_info", 28: "gyro_timestamp",
          29: "is_has_gyro_timestamp", 31: "gyro_calib", 37: "orientation_calib", 41: "is_selfie", 50: "gyro_filter_type", 51: "gyro_type",
          53: "offset_v2", 54: "offset_v3", 62: "is_raw_gyro", 64: "pts_type", 68: "offset_state", 69: "q_i_uav", 70: "r_uav_i", 91: "q_i_wnew", 96: "torch_mode",
          104: "guard_detected_type", 105: "cooling_shell_selected_state", 106: "cooling_shell_algo_state", 110: "resolution_type", 111: "offset_v6", 128: "blend_angle",
          156: "remove_purple_fringing"}
TEXT = {"serial_number", "camera_type", "fw_version", "offset", "original_offset", "offset_v2", "offset_v3", "offset_v6"}


def _varint(b, i):
    v = s = 0
    while True:
        c = b[i]
        v |= (c & 127) << s
        i, s = i + 1, s + 7
        if c < 128:
            return v, i


def message(b):
    """The top level fields of a protobuf message: {number: [value, ...]}; bytes, ints or floats"""
    i, out = 0, {}
    while i < len(b):
        k, i = _varint(b, i)
        t = k & 7
        if t == 0:
            v, i = _varint(b, i)
        elif t == 2:
            n, i = _varint(b, i)
            v, i = b[i:i + n], i + n
        elif t in (1, 5):
            n = 8 if t == 1 else 4
            v, i = struct.unpack_from("<d" if t == 1 else "<f", b, i)[0], i + n
        else:
            raise ValueError(f"protobuf wire type {t}")
        out.setdefault(k >> 3, []).append(v)
    return out


def records(path):
    """{record id: (file offset, size)} of the trailer. Every record has its id and size behind it. In a video the last one, 0,
    is an index of (id, format, size, offset from the trailer's start) for the others; between them there can be padding."""
    with open(path, "rb") as f:
        end = f.seek(0, 2)
        f.seek(max(0, end - 78))
        kind, n, _, size, _, magic = struct.unpack("<HI32sII32s", f.read(78))
        if magic != MAGIC:
            raise ValueError(f"{path}: no Insta360 metadata at the end of the file")
        start, at = end - size, end - 78 - n
        if at < start:
            raise ValueError(f"{path}: the metadata is damaged")
        out = {}
        if kind:                                    # photos: no index
            while True:
                if at < start:
                    raise ValueError(f"{path}: the metadata is damaged")
                if n:
                    out[kind >> 8] = at, n
                if at - start < 6:
                    return out
                f.seek(at - 6)
                kind, n = struct.unpack("<HI", f.read(6))
                at -= 6 + n
        f.seek(at)
        index = f.read(n)
    for i in range(0, n // 10 * 10, 10):
        k, fmt, size, off = struct.unpack_from("<BBII", index, i)
        if size:
            if start + off + size > end:
                raise ValueError(f"{path}: record {k} lies outside the file")
            out[k] = start + off, size
    return out


def record(path, kind):
    at, n = records(path)[kind]
    with open(path, "rb") as f:
        f.seek(at)
        return f.read(n)


def read(path):
    """The named fields of a clip's metadata"""
    m = message(record(path, METADATA))
    out = {}
    for k, name in FIELDS.items():
        if k in m:
            v = m[k][-1]
            out[name] = v.decode() if name in TEXT else v
    return out


def camera(m):
    """X4, X4 Air, X5, X6, ... from camera_type ("Insta360 X4")"""
    return m["camera_type"].replace("Insta360", "").strip()


def offset(m):
    """The lens offset string the SDK works with: version 6 first, moved to the cropped image"""
    o = next((m[k] for k in ("offset_v6", "offset_v3", "offset_v2", "offset") if m.get(k)), None)
    if not o:
        raise ValueError("no lens offset in the metadata")
    if "window_crop_info" in m:
        c = {k: v[-1] for k, v in message(m["window_crop_info"]).items()}
        if c.get(5) or c.get(6):
            raise NotImplementedError("off-centre window crop")
        src, dst = (c.get(1, 0), c.get(2, 0)), (c.get(3, 0), c.get(4, 0))
        if all(src) and all(dst) and src != dst:
            o = crop(o, src, dst)
    return o
