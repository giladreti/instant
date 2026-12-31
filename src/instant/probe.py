"""What a video file says about itself, as ffprobe tells it, but from PyAV: Windows has an ffmpeg with instant, but no ffprobe"""
import subprocess

RANGES = {1: "tv", 2: "pc"}
SPACES = {0: "gbr", 1: "bt709", 4: "fcc", 5: "bt470bg", 6: "smpte170m", 7: "smpte240m", 8: "ycgco", 9: "bt2020nc", 10: "bt2020c"}
PRIMARIES = {1: "bt709", 4: "bt470m", 5: "bt470bg", 6: "smpte170m", 7: "smpte240m", 8: "film", 9: "bt2020", 10: "smpte428", 11: "smpte431", 12: "smpte432"}
CURVES = {1: "bt709", 4: "bt470m", 5: "bt470bg", 6: "smpte170m", 7: "smpte240m", 8: "linear", 9: "log100", 10: "log316", 11: "iec61966-2-4", 12: "bt1361e", 13: "iec61966-2-1", 14: "bt2020-10", 15: "bt2020-12",
          16: "smpte2084", 17: "smpte428", 18: "arib-std-b67"}


def _open(path):
    import av
    try:
        return av.open(str(path))
    except av.FFmpegError:                     # what callers know from ffprobe
        raise subprocess.CalledProcessError(1, "ffprobe") from None


def streams(path):
    """A dict for each stream, with ffprobe's names; what the file does not say is not there"""
    out = []
    with _open(path) as f:
        for s in f.streams:
            c = s.codec_context
            d = {"codec_type": s.type, "codec_name": c and c.name, "nb_frames": s.frames or None, "duration_ts": s.duration, "time_base": str(s.time_base), "bit_rate": c and c.bit_rate or None,
                 "duration": s.duration and float(s.duration * s.time_base)}
            if s.type == "video":
                d.update(width=c.width, height=c.height, pix_fmt=c.pix_fmt, r_frame_rate=f"{s.base_rate.numerator}/{s.base_rate.denominator}", color_range=RANGES.get(int(c.color_range)), color_space=SPACES.get(int(c.colorspace)),
                         color_primaries=PRIMARIES.get(int(c.color_primaries)), color_transfer=CURVES.get(int(c.color_trc)))
            elif s.type == "audio":
                d["channels"] = c.channels
            out.append({k: v for k, v in d.items() if v is not None})
    return out


def video(path):
    """Of the first video track, or {} if there is none"""
    try:
        return next((s for s in streams(path) if s["codec_type"] == "video"), {})
    except (subprocess.CalledProcessError, OSError):
        return {}


def key_before(path, second):
    """When the last picture before that moment was that can be decoded by itself, or None"""
    try:
        with _open(path) as f:
            s = f.streams.video[0]
            f.seek(int(second / s.time_base), stream=s)
            for p in f.demux(s):
                if p.pts is not None:
                    return float(p.pts * s.time_base)
    except (subprocess.CalledProcessError, OSError, IndexError):
        pass
    return None
