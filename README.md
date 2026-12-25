# insv

Stitches Insta360 clips (`.insv`) into 360 video or pictures, on the command line or in a browser. It uses only the
algorithms of Insta360's MediaSDK 3.2.0, rebuilt step by step in Python with the pixel work in ffmpeg's OpenCL filter,
and checked against the SDK frame by frame. The SDK is not needed to run it.

[docs/sdk](docs/sdk/README.md) describes what the SDK does: an overview that says for each step whether ours is exact, and a file per feature.

## What matches the SDK

With the SDK run on the same computer (Intel GPU, software decoding), 1024x512 pictures, clips from X4, X4 Air, X5 and X6:

- pictures with the template and the optical flow stitch, with and without FlowState: every pixel equal;
- the colour sliders on top of that: every pixel equal;
- video: the bytes handed to the encoder are equal. The encoder's settings are our own.

Another GPU may round differently, both here and in the SDK.

Not there yet: the dynamic and AI stitch, stitch fusion, denoise, deflicker, defringe, colour plus,
10 bit export, lens guards and cases, and colour spaces other than BT.709.

## Install

Linux with [uv](https://docs.astral.sh/uv/), and ffmpeg with `program_opencl` and a GPU OpenCL driver (tested: ffmpeg 6.1.1, Intel).

```bash
uv sync
```

## Use

```bash
uv run insv info clip.insv
uv run insv video clip.insv out.mp4                          # 5760x2880, optical flow, FlowState
uv run insv video clip.insv out.mp4 --size 3840x1920 --codec libx265 --crf 20
uv run insv frames clip.insv folder --start 100 --count 5     # folder/100.png ...
uv run insv photo picture.insp out.jpg                        # quality 100, as the SDK writes it
uv run insv web ~/Videos --out ~/Videos/exports               # http://127.0.0.1:8360/
```

The SDK's colour sliders are `--exposure`, `--highlights`, `--shadows`, `--contrast`, `--brightness`, `--blackpoint`, `--saturation`, `--vibrance`,
`--warmth`, `--tint` (-100 to 100) and `--definition` (0 to 100, local contrast), for `frames` and `video` and on the web page.

`--stitch template` keeps the seam still. `--stitch optflow`, the default as in the SDK, moves it to where the two lenses agree.
`--direction-lock` lets the view follow the camera's heading, smoothed.
Optical flow builds on the frames before, so a picture depends a little on the frame the run started at; the SDK has this too.
The web preview starts at the frame it shows.

An export at 5760x2880 makes about two frames a second on an Intel laptop GPU.

## Tests

```bash
uv run pytest
```

They compare with captures of the SDK in `.oracle/`, which `tools/oracle/` makes and which are not in the repository.
Without them the comparisons are not run.
