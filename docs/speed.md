# Where the time of an export goes

Measured on 27 December 2026 on the user's laptop (i7-1165G7, 4 cores, 8 threads, its own graphics chip) while others worked on it, so the wall clock says little: old and new
code took turns, and processor time counts for more. 5760x2880, everything that is on by default. `tools/times.py video CLIP OUT --count 40` prints all of it again.

## Before and after

Milliseconds of processor time a frame; the graphics chip's own time where named. X4: 8 bits, H.264. X6: 10 bits, H.265. The clips were decoded on the processor here.

| | X4 before | X4 now | X6 before | X6 now |
|---|---|---|---|---|
| Decoding (none of it by default: the graphics chip does it) | 496 | 521 | 214 | 257 |
| Denoise: motion search | 619 | 369 | 643 | 270 |
| Denoise: weights | 211 | 20 | 176 | 24 |
| All of instant's main process, with these two, the seam search and fusion | 2070 | 891 | 2108 | 882 |
| Workers: maps and weights | 140 | 87 | 124 | 65 |
| First ffmpeg: stitch, defringe | 220 | 311 | 304 | 317 |
| Second ffmpeg: averaging, conversion and encoder | 721 | 773 | 4395 | 4459 |
| Graphics chip | 139 | 166 | 190 | 195 |

What did not change differs by what else ran on the computer.

Wall clock, decoded by the graphics chip as by default, old, new and `--codec hevc_vaapi` always in that order, every run:

| | before | now | now, `--codec hevc_vaapi` |
|---|---|---|---|
| X4, whole export of 60 frames | 31.8, 38.8 s | 20.5, 25.9 s | 19.5, 24.3 s |
| X6, whole export of 40 frames | 45.8, 47.7 s | 48.0, 36.7 s | 22.0, 17.5 s |
| X4, a frame once it runs | 0.58, 0.45, 0.39 s | 0.37, 0.28, 0.35 s | 0.28, 0.32, 0.26 s |
| X6, a frame once it runs | 0.95, 1.27, 1.29 s | 0.99, 0.96, 0.85 s | 0.43, 0.47, 0.37 s |

So an 8 bit export takes about two thirds of the time. A 10 bit one gains little and not every time, as x265 holds it up; there only the other encoder helps.
Starting, up to the first finished picture, X4: 14.9 to 3.4 s, one run each. The first time, and when options need another program, it was 10.5 s.

On their own, on 14 frames that had been decoded before:

| | before | now |
|---|---|---|
| Seam search, X4, wall / processor | 170 / 620 ms | 62 / 105 ms |
| Denoise's search, X4, wall / processor | 195 / 800 ms | 70 / 235 ms |

## What was done

- **Seam search.** The flow of a direction ran on eight threads, which mostly waited for each other: the pictures have 540x30 points. Now each direction has one thread. The edge of the
  mask and the strip of the lens map are compiled code.
- **Denoise.** Its search stays on the processor, block after block in the SDK's order. The difference of two blocks takes one instruction for 16 bytes again; LLVM had stopped finding it by itself.
- **glibc's float functions** are called from compiled code instead of one by one from Python.
- **Starting.** ffmpeg compiled about six OpenCL programs, one after another, at every start. Intel's driver can keep them, but goes by the file's name too; `programs.py` gives a program
  always the same one. ffmpeg starts beside the first frames, not after them.

All of this gives the same bytes as before.

## The encoder

It holds the export up. Without one, X4 took 0.27 in place of 0.42 s a frame, X6 0.31 in place of 0.94. `--codec hevc_vaapi` lets the graphics chip encode, as an option, since its pictures
are not those of the SDK's encoder. H.265 always: its H.264 stops at 4096 pixels. For 10 bits it halves the time, for 8 bits it hardly matters. At 2880x1440 and 45 Mbit/s, 12 frames, its
pictures were as close to the raw ones as x265's (PSNR of the brightness, X4: 30.4 against 30.6 dB; X6: 55.3 against 54.9).

The chip hangs now and then when two programs decode on it. Encoding beside decoding did not add to that: 8 exports one at a time and 8 in pairs, of X4, X4 Air, X5 and X6 with 40 or 60 frames,
and no new `GPU HANG` in the kernel's log. That is a short test; a long export has not been tried. Decoding still takes turns through the lock in `render._alone`.

## Tried and left out

- **The encoder in a process of its own**, beside the filters: the same files, byte for byte, but not faster.
- **The denoiser's search in OpenCL**: only few blocks could be searched at once, as each starts from its neighbours' results, and it no longer holds the export up most.
- **Reading the seam's strips with weights worked out beforehand**: 10 to 20 % of a step that is 5 % of the whole.

## Previews with the SDK's networks

The web page keeps a network running for five minutes after a preview (`keeper.py`), at most three. Opening one took 7 s when the SDK's library was not in memory yet. When it was, a preview
with the AI stitch took 3.1 in place of 4.1 s, and with the SDK's defringe or colour plus about the same as before. Three of them take up to 800 MB.
