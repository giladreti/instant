# Video export

Part of [what the SDK does](README.md); step numbers are those of the overview. Checked with software decoding and encoding
(`-enable_soft_decode -enable_soft_encode`).

## 14. Pictures

The SDK does not encode the stitched picture directly. For every frame it draws

1. the stitch, as in step 9, to an 8 bit RGB target (10 bit for 10 bit clips). With a filter after the stitch
   ([colour sliders](colour-sliders.md), [the networks](defringe-colour-plus.md)) this has the depth of the export instead, 8 bit, and the
   last filter's 8 bit picture is copied to the 10 bit target that step 2 reads;
2. luma and chroma of it at the same depth. A chroma sample is made from one pixel, the lower left of its 2x2 block, not from the mean;
   On X4 Air, X5 and X6 [defringe](defringe-colour-plus.md) works on this picture;
3. that YUV picture back to an RGB target, with the chroma interpolated;
4. luma and chroma again.

Colours are BT.709, but see [other colour spaces](colour-spaces.md); the range (full or limited) is the clip's. The 10 bit target rounds as `rt_unorm10` in `kernels/mesa.cl` says.

Steps 3 and 4 have 8 bits and give yuv420p. With `-enable_10bit` and a 10 bit clip they have 10, with the same shaders and
constants as step 2, and give yuv420p10le.

## 14a. Which encoder

`VideoExportImp::InitExporterInfo` (0x4ff1780) picks the encoder and its settings:

| | libx264 | libx265 (`-enable_h265_encoder`) |
|---|---|---|
| in the SDK | core 164 r3107 | 3.6+20 |
| preset, tune | veryfast, zerolatency | veryfast, zerolatency |
| profile | baseline | main; main10 for 10 bits |
| level | 41, whatever the size | 120 is set, but FFmpeg does not pass it on |
| x264-params | `force-cfr=1`, set with the bitrate (`FFmpegEncoder::ParseSetting`, 0x746f010, case 14) | – |

Both: `b` is `-bitrate`, by default the `bit_rate` FFmpeg reports for the clip's first video track; `g` is `(int)(fps + 0.5)`
(`FMediaFrameWriter::InitVideo`, 0x51551d0); the encoder's time base is one frame, 1001/30000 or 1/25. Threads are left to the encoder.
With `zerolatency` libx264 cuts a picture into as many slices as the computer has processors (fewer for low pictures), so
the SDK's own file depends on the computer, and ours follows it.

`-enable_10bit` always means H.265 (`10bit export requires H.265, auto-switching from H.264`). For an 8 bit clip it is
ignored: the file is byte for byte the one without the option, H.264 included.

The shaders of the 10 bit passes read a 10 bit picture through the GPU's sampler, which divides by 1023 with correct rounding. OpenCL's own
division does not, on this GPU; that made about one sample in ten million differ by one (`unorm10` in `kernels/export.cl`).

The releases of x264 (r3108) and x265 (3.5) in Ubuntu 24.04 give the same streams, NAL unit for NAL unit, except for the SEI that names the release.

## 14b. Frame count and times

`ProjectPreprocessor::GetClipTimeInfo` (0x50b2190), with times in ms as doubles:

    step   = 1000 / fps
    end    = duration of the first video track (rounded to ns) + step       added for the first and the last clip of a project
    frames = (int)(trunc(end * 10000) / trunc(step * 10000))

A normal clip of n frames thus gives n + 1, and as there is no picture for the last one, picture n - 1 comes twice.
Frame i has the time i * step; the rate is the clip's.

The sound has [a page of its own](sound.md).

## Checked

Whole clips, from the .insv file to our mp4 against the SDK's (optical flow, FlowState, 1024x512 unless noted): every decoded frame and every NAL
unit but the SEI equal, and every sound sample.

| Clip | Export | Frames |
|---|---|---|
| X4 | default; `-bitrate 6000000` with H.264; `-enable_10bit` (falls back to 8 bits); at 5760x2880 | 96 each |
| X4 Air | default | 239 |
| X5 | default | 87 |
| X5, 25 fps | default | 612 |
| X6 | default; H.265; 10 bit; 10 bit with four colour sliders | 325 each |
