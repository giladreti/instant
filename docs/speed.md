# Where the time of an export goes

Two rounds of work: 27 December 2026, from "The first round" on, and 28 December, "Against the SDK". Everything on the user's laptop (i7-1165G7, 4 cores, 8 threads, its own graphics chip).

## Against the SDK

The X4 clip, 95 frames, 5760x2880, optical flow, FlowState, sound: `MediaSDKTest` with its software decoder and encoder, and `instant video --plain`. By turns, the order swapped in the second of three
rounds, with all places of the queue held so that nothing else heavy ran. "Before" is commit 2c05d14, "now" 9a03f9e.

| | runs that count | wall, middle | wall, all runs | processor (user + sys), middle |
|---|---|---|---|---|
| SDK | 3 | 17.1 s | 16.8 to 17.7 | 110 s, 4 of them sys |
| before | 3 | 20.1 s | 20.0 to 21.2 | 98 s, 14 sys |
| now | 2 of 7 | 19.1 s | 19.1 to 20.9 | 117 s, 16 sys |
| prototype, see below | **0 of 8** | 16.4 s | 16.1 to 17.6 | 91 s, 6 sys |

**An export is still about 12 % slower than the SDK's.** What to know about these numbers:

- A run counted if everything else used at most half a thread meanwhile. No run of the prototype passed: 0.83 to 1.35 threads were not accounted for, and in most runs of "now" 0.66 to 1.06. For the SDK and
  "before" it was never above 0.35. A look at the processes during one run of "now" showed no other program above 0.25, so it may be work of ours that the count misses. That is not proven.
- Two runs of the SDK after a pause of the computer took 12.2 and 13.0 s, with 74 and 78 processor seconds; no run of ours was made in that state. So the SDK's lead may be larger on a rested computer.
- Processor seconds grow when more runs side by side, as two threads share a core and the clock goes down. They compare like with like only.
- On a busy computer the times scatter by a quarter, and the SDK's lead was larger.

With everything that is on by default there was no quiet round. Three rounds on a busy computer (load 9 to 18): the SDK with denoise and fusion 33.6, 38.2 and 33.5 s; ours, which also corrects colour fringes, before 31.3, 36.6
and 34.8 s, now 31.7, 32.8 and 34.7 s. So about as fast as the SDK there, and no gain shown from this round of work.

Files of "before" and "now" are the same byte for byte: 12 frames each of X4, X4 Air, X5 and X6, plain and with the defaults, X6 in 10 bits also plain, and the whole X4 clip plain.

**What holds it up.** The encoder, x264 with the SDK's settings, takes about 110 ms a frame when it runs alone. ffmpeg 6 does nothing else while it encodes, so stitching, 85 ms, waited for it. Now they overlap.
With other work on the graphics chip the stitch is the slowest instead. For 10 bits it is x265, as below.

**System time**, 170 to 200 ms a frame, 4 or 5 times the SDK's, which does everything in one process:

| | ms a frame |
|---|---|
| three hops of 24.9 MB through pipes: decoder, Python, stitch, encoder | 25 to 35 for both ends together |
| the stitching ffmpeg, its pipes included: to and from the graphics chip, new memory for every picture (7,500 page faults), waiting | 100, now 60 to 70 |
| the decoder, its pipe included: from the video engine, new memory | 40 to 55 |

These were measured one by one and overlap, so they do not add up.

**What was done:**

- **The encoder has an ffmpeg of its own** (`detour.Apart`), and the last picture leaves the graphics chip with its bytes as in a file, so nothing takes it apart and puts it together again.
- **ffmpeg sleeps while the graphics chip works** (`programs.WAIT`). Intel's driver asked 2,800 times a frame. 1.9 of 53.6 processor seconds less for 40 frames.
- **The strips along the seam** are read in loops that the compiler does several numbers at a time: X4 5.3 in place of 13.7 ms a strip.

Only the first showed in the wall time. The other two showed step by step; a later comparison of both together on a busy computer, 53 to 56 processor seconds, did not show them.

**Left out,** as the whole export gained less than the noise:

- Decoding, reading the strips and moving the seam side by side, also on top of the prototype.
- The last two passes in one kernel: the stitching ffmpeg took 83 in place of 94 ms, the export the same.
- Larger pipes, a lower priority for all but the encoder, the lens maps as compiled code (9.5 in place of 15 ms), giving out the first pictures earlier.

**The next step, undecided: the stitch in our own process.** A prototype for X4 with `--plain` runs the same kernels through pyopencl, on memory that processor and graphics chip share. That stage alone took 8 ms of
processor time a frame in place of about 90, and the file was the same byte for byte. No other camera, 10 bits or option was tried. It would be a module of about 200 lines, changes in `render.py` and `detour.py`, and pyopencl
as a dependency. The defaults (denoise, defringe, fusion) would gain nothing until they are moved, too, which is the larger part.

## The first round, 27 December

Measured while others worked on it, so the wall clock says little: old and new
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

- **The encoder in a process of its own** was left out here, as it was not faster then. Since 28 December it is in, see above.
- **The denoiser's search in OpenCL**: only few blocks could be searched at once, as each starts from its neighbours' results, and it no longer holds the export up most.
- **Reading the seam's strips with weights worked out beforehand**: 10 to 20 % of a step that is 5 % of the whole.

## Previews with the SDK's networks

The web page keeps a network running for five minutes after a preview (`keeper.py`), at most three. Opening one took 7 s when the SDK's library was not in memory yet. When it was, a preview
with the AI stitch took 3.1 in place of 4.1 s, and with the SDK's defringe or colour plus about the same as before. Three of them take up to 800 MB.
