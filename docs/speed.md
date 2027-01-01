# Where the time of an export goes

Five rounds of work: 27 December 2026, from "The first round" on, 28 December, "Against the SDK", two on 30 December and one on 31 December, which come first, the latest at the top. Everything on the user's laptop (i7-1165G7, 4 cores, 8 threads, its own graphics chip).

## 31 December: a third less than the SDK, or a third of it

A quiet computer, middle of three. "Before" is the commit "Decode on the chip for lamp flicker, too". The short exports ran by turns, but for the 23.5 and the 7.4, which are from three hours earlier; of the long ones "before", "now" and the SDK are three series of the same night. Seconds, 5760x2880:

| | before | now | SDK |
|---|---|---|---|
| X4 Air, 238 frames, one export after another: `--plain` | 33.2 | **30.4** | 47.6 |
| the defaults | 41.5 | **38.4** | 76.1, with its fusion and denoise and no defringe |
| `--fast` | 31.1 | **24.9** | the same 76.1 |
| `--plain --fast` | 21.0 | **14.8** | the same 47.6 |
| X4, 95 frames, after 45 s of rest: `--plain` | 10.3 | **9.1** | 10.8 |
| the defaults | 11.6 | **10.1** | 23.5 |
| `--fast` | 10.4 | **8.9** | the same 23.5 |
| `--plain --fast` | 7.4 | **6.1** | the same 10.8 |

The SDK finds no hardware here to decode or encode with: it only knows NVIDIA's.

**What was done**, with the same pictures but for `--fast`:

- **Fewer pictures between the kernels.** What a full picture costs the chip is mostly writing it to memory and reading it again. The stitch now makes defringe's small picture as well, and the last kernel before the encoder makes yuv
  itself (`kernels/pack.cl`, `kernels/defringe_pack.cl`). 63 ms of the chip a frame became 53, with `--plain` 27 became 19. A kernel that goes on without the picture has to round as the picture does: `tests/test_own_kernels.py`.
- **Lens maps and weights in C** (`maps.c`): 49 ms of a worker process a frame became 6 (beside other work, so both too long), the same numbers to the last bit. Fusion's reading of the seam, too.
- **`--fast` without copies**: the chip puts its picture straight into the encoder's memory.
- **`--fast` with the chip's low power encoder** (`encode.c`). It has fixed function parts for what the usual one computes on the chip's other units, which the stitch needs. Its own bitrate control needs firmware that is not loaded here, so instant keeps the
  bitrate itself: it chooses a quality for each second of pictures by what the second before took.
- **One lock for the video engine.** Decoder and encoder used it at the same time, and in one `--plain --fast` before this round it hung; the export went on by the processor and took 53 s. No hang since.

**`--fast` against the stitched pictures**, brightness only; "worst place" is 480x270 pixels of one frame:

| | usual encoder | `--fast` before | `--fast` now |
|---|---|---|---|
| X4, 40 frames | 8.1 MB, 27.8 dB, SSIM .818, worst place 22.6 dB | 7.8 MB, 29.4, .852, 23.3 | 8.7 MB, 30.3, .874, 25.4 |
| X4, leaves, 40 frames | 7.0 MB, 30.8 dB, .869, 23.1 | 6.9 MB, 32.6, .894, 25.6 | 5.8 MB, 32.4, .890, 27.2 |
| X4, 1920x1080 view, 40 frames | 8.1 MB, 39.3 dB, .977, 34.5 | 7.8 MB, 41.6, .980, 37.3 | 5.8 MB, 39.7, .972, 36.7 |
| X5, 30 frames | 12.4 MB, 50.3 dB, .994, 45.1 | 11.4 MB, 52.3, .995, 49.1 | 11.9 MB, 52.0, .995, 48.2 |
| X6, 10 bits, 30 frames | 4.6 MB, 50.8 dB, .998, 39.4 | 4.6 MB, 50.8, .998, 40.2 | 4.2 MB, 50.4, .997, 40.7 |

The first second can miss the bitrate by a third or more, as the sizes show; from the third on it is near. The very first picture is about as good as the usual encoder's, no longer much better.

**x264** gives the same bytes from a build of our own, so that was tried: for this processor 1 % quicker, with a profile 3 %, with link time optimisation 5 %, of x264 alone. Not worth a library of our own. Without AVX-512 it is as quick as with it.
It needs 64 ms a frame on the rested computer, 6 of the 9 s of the short `--plain` export; so with the SDK's own picture that one cannot get much quicker.

## 30 December, second round: looks, lamps, films and single pictures

Measured as in the round below; "before" is the commit "Ctrl-C ends an export at once". Seconds, middle of three:

| X4, 250 frames, one export after another | before | now |
|---|---|---|
| 5760x2880, the defaults and `--enhance vivid` | 70.8 | **43.8** |
| 1920x1080 view with keys, the defaults and `--enhance vivid` | 29.2 | **17.4** |
| 5760x2880, the defaults and `--deflicker 50` | 101.4 | **70.5** |
| film of the sphere, about 250 frames | 43.4 | **39.9** |
| film of a flat view with a cut, a speed and fades | 18.6 | 18.2 |
| 5760x2880, the defaults (nothing was to change) | 40.2 | 40.5 |

| Editor, paused, from the request to the finished file | X4, 3 s | X4 Air, a 26 s clip cut out of a long recording |
|---|---|---|
| another moment, full size | 3.3, now **0.9** | 6.8, now **1.4** |
| another moment, 1920 wide | 1.5, now **0.8** | 5.5, now **1.3** |
| vivid on top, full size | 1.2, now **0.45** | 1.4, now **0.8** |
| vivid in a flat view | 0.7, now **0.4** | 1.0, now **0.7** |

The page itself waits 0.35 s before it asks, and the browser still has to show the picture; both are not in these numbers. One request for the Air's flat view took 6.3 s and another 2.6 s, the third 0.7;
about 30 later ones on the quiet computer all took 0.7, so the reason is not known.

| Command line | before | now |
|---|---|---|
| `frames`, one, 5760x2880 | 3.9 | **1.4** |
| the same with vivid | 3.9 | **1.5** |
| `frames`, 20 | 18.3 | **9.2** |
| `frames`, one of the Air's clip | 7.8 | **1.9** |
| `photo` | 7.5 | 6.4, within what the runs differ |
| `photo --no-denoise` | 1.4 | 1.4 |
| `--help`, `info` | 0.06, 0.35 | the same |

**What was done**, all with the same pictures:

- **Enhance, looks and lamps** (`own` in `enhance.py` and `looks.py`, `steps` in `lampflicker.py`) are steps for the chip in our process. Only one thing had held them back: ffmpeg's running mean over 30 frames,
  now `kernels/mean.cl`, with the same rounding.
- **Lamps**: the search for the flicker decodes on the chip, and the correction for the seam search runs beside the rest and uses its memory again.
- **Films**: one encoder stays open over all shots and takes the pictures as they are (`export.film`, `export.Part`). ffmpeg only writes the file.
- **Single pictures** take the same way as a video. PNG is compressed by all processors at once (`picture.py`): 0.25 s in place of 2, and the files are smaller.
- **The editor** has a process waiting that has loaded everything, and gets BMP in place of PNG.
- **The gyro's loops in C** (`gyro.c`): 0.2 in place of 3.6 s for 525,000 samples, nine minutes. A clip that was cut out of a recording keeps the samples of all of it, and every export and every paused picture went through them.

**Not done, and why:** a photo's time is the SDK's own denoiser (4.7 of 5.3 s in one look inside). Of 265 processor seconds in 250 frames with vivid x264 takes 161, and nothing else has 10 % that could go with the same
picture. Vivid takes 24 ms of the chip a frame, of which 4 could go.

## 30 December: everything in our own process

A quiet night (others below 0.25 threads in every run), versions by turns, order swapped every second round, middle of three. "Before" is the commit "Walkthrough film, its script and the program that makes it". Seconds:

| X4 | before | now | now, `--fast` | SDK |
|---|---|---|---|---|
| 5760x2880, the defaults, 250 frames, one export after another | 64.2 | **40.0** | **28.9** | |
| 1920x1080 view with keys, the defaults, 250 frames, one after another | 30.0 | **16.2** | **14.2** | |
| 5760x2880, the defaults, 95 frames, after 45 s of rest | 22.7 | **12.3** | **10.3** | 23.6, with its fusion and denoise and no defringe |
| 1920x1080 view with keys, 95 frames, rested | 8.1 | **5.6** | **5.3** | |
| 5760x2880, `--plain`, 95 frames, rested | 14.8 | **10.0** | | 11.5, six runs |

A run varies by 3 % or less, but for one of 46.5 s among the 40.0 and one of the SDK's of 13.0. A whole clip of 1,092 frames took about 175 s, with steady memory (1.15 GB).

**Rested or not** makes such a difference because of the laptop's power limit: 15 W on average over half a minute. A long export runs at that limit, with processor and graphics chip at half their clock or less. Then only less work a
frame helps, wherever it is done. The computer's own "performance" power mode may raise the limit; that was not tried, as it is a setting of the whole computer.

**What was done**, all with the same pictures:

| | before | now |
|---|---|---|
| Stitch and all passes (`chip.py`, `kernels/own.cl`, `kernels/defringe_own.cl`): several pixels a work item, a picture of u and v at half the size, fused passes | 89 ms of the chip | 45 |
| Decoding (`decode.c`, `decoder.py`): the chip copies its pictures itself to memory that both share | 125 ms of the processor | about 15 |
| Denoise's motion search and weights (`search.c`) | 99 ms of the processor | about 30 |
| Seam search (`seam.c`) | 38 ms of the processor | 27 |
| Encoder (`encode.c`): x264 in our process; with the steps above no picture goes through a pipe any more | 78 s of system time in 250 frames, all processes | 7 |
| Decoding beside the seam search, not in turns with it | | `--fast` 30.4 to 28.5 s |

x264 itself, with the settings that make the SDK's picture, is now more than half of the processor time.

**`--fast`** gives the encoder's work to the graphics chip (H.265, same bitrate, no B pictures, the driver's quickest setting). Against the stitched pictures without loss, brightness only:

| | usual encoder | `--fast` |
|---|---|---|
| X4, 5760x2880, leaves, 40 frames | 7.0 MB, 31.2 dB, SSIM .878, worst place 24.1 dB | 6.8 MB, 33.4 dB, .906, 26.2 dB |
| X4, another clip, 40 frames | 8.1 MB, 27.4 dB, .808, 19.6 dB | 7.5 MB, 29.1 dB, .842, 20.7 dB |
| X4, 1920x1080 view, 40 frames | 6.9 MB, 41.6 dB, .980, 36.6 dB | 6.6 MB, 44.3 dB, .985, 39.4 dB |
| X5, 30 frames | 12.5 MB, 50.4 dB, .994, 43.1 dB | 11.9 MB, 52.7 dB, .996, 47.0 dB |
| X6, 10 bits, 30 frames; the usual encoder is x265 | 4.9 MB, 50.2 dB, .995, 39.0 dB | 5.0 MB, 50.2 dB, .995, 39.3 dB |

A place is 480x270 pixels of one frame. So it is not only quicker, but at least as good. It is not the default because it is not the file that the SDK makes, and H.265 does not play everywhere. In fine leaves it is a little softer where the usual
encoder leaves blocks.

**Not done, and why:** the chip's low power encoder (needs firmware that is not loaded here); a lighter denoise for `--fast` (without any denoise it would be 24.6 in place of 30.2 s, so a light one gains little);
Rust (Python itself takes hardly any time: the loops are in C or on the chip).

**A crash to know about:** the video engine hung when both lenses' pictures were given to it at once. `decode.c` waits for each lens, as ffmpeg does; no hang in some hundred exports since.

## Against the SDK

The X4 clip, 95 frames, 5760x2880, optical flow, FlowState, sound: `MediaSDKTest` with its software decoder and encoder, and `instant video --plain`. By turns, the order swapped in the second of three
rounds, with all places of the queue held so that nothing else heavy ran. "Before" is the commit "Defringe corrects the lens's colour shift", "now" a state shortly before "Stitch in our own process".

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

What came next: the round of 30 December, at the top.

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
