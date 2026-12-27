# Lamp flicker: our own method (`lampflicker`)

Not the SDK's deflicker, and off by default. The SDK's is described in `docs/sdk/deflicker.md`; the two exclude each other.

**Tested on simulated light only.** No clip we have shows bands; the first real one may behave differently.

## Use

`--deflicker auto` with `instant video` and `instant frames` looks for bands and says so when it finds none; then the output is byte for byte what it is without the option.
`50` and `60` are the mains' Hz and remove without a test. They are needed where bands stand or crawl (`60` at 29.97 or 59.94 fps, `50` at 25 or 50) or are too faint for `auto`.
On the web page it is under Filters and shows in exports only: before the first frame it has to read a second or more of the clip on both sides (five seconds for bands that crawl).
Not for photos: in a single moment bands cannot be told from the scene.

## The problem

Lamps on the mains pulse at twice its frequency: 100 Hz on 50 Hz mains, 120 Hz on 60 Hz. The rows of a frame are exposed one after the
other (9 to 21 ms from first to last, by camera), so with an exposure shorter than a pulse they catch different parts of it: bright and dark
bands. With an exposure `E` the swing of harmonic `k` shrinks by `sinc(k f E)`; at exactly 1/100 s (1/120 s) or a multiple it is
gone, which is why cameras choose such times indoors when they can. Fluorescent tubes add colour, as the blue phosphor goes dark before the red.

How the bands move depends on the frame rate:

| light | 25 fps | 29.97 fps | 50 fps | 59.94 fps |
|---|---|---|---|---|
| 100 Hz | stand still | 10.1 Hz: every third frame alike | stand still | 19.9 Hz |
| 120 Hz | 5 Hz: every fifth frame alike | 0.12 Hz: crawl, 8 s to pass | 20 Hz | 0.12 Hz: crawl |

Bands that stand still do not flicker, but they are stripes on the wall, and no filter over time removes them.

## How it works

The clip says when each row was exposed, for how long, and how the camera turned. So the phase of the light at every row of every
frame of both lenses is known up to a constant, and a direction of the room can be followed while the bands pass over it.

1. `pictures`: both lenses at 96x192, as RGB. `follow`: the brightness of 64x32 directions of the world (equirectangular), through the
   gyro and the lens model, with the row each one was on.
2. `fit`, every 0.4 s, over a second or more: for each direction, `log brightness = a slow curve + sum over 5 harmonics of
   c_k * sinc(k f E) * exp(2 pi i k f t)`, `t` being the time of its row. The slow curve is taken out; frames that do not fit (somebody
   walks by) lose weight; the equations of neighbouring directions of both lenses are added up, so walls help busy corners; a prior pulls
   `c` to 0 where the frames say nothing. `c` has its own value for each colour and direction, so a lamp-lit wall next to a window works.
3. `score`, every 4 s: the light must explain more than frequencies 3 to 6 Hz beside it, which no lamp has. Elsewhere the gains are 1, and if no
   place passes, `find` returns None and nothing is touched: the clip stays the same bit for bit.
4. `gains`: for each frame and lens a table of 48x192 gains for R, G, B. `lampflicker.cl` multiplies the decoded planes with it before
   the stitch, where rows are still rows. Next to white it fades out: clipped light is not in the file.
5. `Lamp.correct` does nearly the same to the pictures that optical flow, dynamic, the AI stitch and fusion look at.

## How well

No clip we have shows bands (below), so the answer was made: a light curve integrated over the exposure, row by row, multiplied in linear
light (sRGB curve) onto real frames, with a share of the room's light from 0.35 to 1, the mains 0.03 Hz off and wandering. Errors
in % of the rows' brightness, both lenses, 80 to 90 frames; "step" is the change of that error from one frame to the next, which is what one sees.

| clip, light, exposure | row before | after | step before | after |
|---|---|---|---|---|
| X4, 100 Hz, LED without smoothing, 1/500 | 13.4 | 1.8 | 23.0 | 1.8 |
| X4, 100 Hz, LED in 40 % pulses, 1/500 | 29.8 | 7.6 | 48.5 | 4.4 |
| X4, 100 Hz, tube, 1/200 (red against blue: 8.2 to 1.0) | 8.1 | 0.9 | 14.1 | 1.2 |
| X4 Air, 100 Hz, LED, 1/500 | 13.7 | 1.5 | 23.6 | 1.3 |
| X6, 100 Hz, LED, 1/500, a hand moving in front | 14.4 | 2.1 | 24.6 | 2.3 |
| X4, 120 Hz (crawls), LED, 1/500 | 12.7 | 4.7 | 0.4 | 0.3 |
| X4 Air, 120 Hz (crawls), LED, 1/500 | 13.3 | 3.0 | 0.5 | 0.2 |
| X6, 120 Hz (crawls), LED, 1/500 | 14.2 | 5.2 | 0.6 | 0.3 |

`score` on clean clips: X4 0.07, X4 Air 0.27, X5 0.22, X5 at 25 fps 0.09, X6 0.21; with the LED 130 to 7000. The limit is 1. A lamp of 10 % ripple that
gives a tenth to a half of the light (bands around 1 %) is found on X5 and X6, not always on X4 and X4 Air.
Crawling light asked for on clean clips puts in a wrong shading of 1.9 % (X4 Air) and 7.2 % (X4).

Time: the filter is lost in the noise of decoding (60 frames of 2 x 2880x2880: 11.29 s without, 11.36 s with, and 1.6 s once to compile); the gains take
26 to 40 ms of one core for each frame, the search is a pass over the clip before the export, 150 to 165 ms a
frame with decoding, on two threads of a busy computer (X4 95 frames 15.7 s, X6 324 frames 47.3 s; both correctly found nothing).

### Whole exports

The first 60 frames of four clips were written again with the light in the pictures and a short exposure in the trailer, and once without the light. 36 frames of each were
exported at 1024x512 with all defaults (optical flow, fusion, denoise, defringe, lens guard on the X4). Errors in % against the export without the light, over blocks of 16x16 pixels:

| clip, light, exposure, option | block before | after | step before | after |
|---|---|---|---|---|
| X4 (8 bit), 100 Hz, LED, 1/500, `auto` | 15.6 | 2.5 | 26.7 | 2.1 |
| X4 Air (8 bit), 100 Hz, LED, 1/500, `auto` | 13.5 | 2.0 | 22.9 | 1.9 |
| X5 (8 bit, 25 fps), 120 Hz, LED, 1/500, `auto` | 13.2 | 3.2 | 15.9 | 3.5 |
| X6 (10 bit), 100 Hz, tube, 1/333, `auto` (red against blue: 11.1 to 2.6) | 13.0 | 2.2 | 22.2 | 2.6 |
| X6 (10 bit), 120 Hz (crawls), tube, 1/333, `60` | 10.7 | 3.8 | 0.6 | 0.4 |

Without the option, exports were byte for byte those of the branch before (video of 6 frames, 2 pictures; X4, X4 Air, X5, X6), and so they were with `auto` on these clips, which do not flicker.

### The seam

What moves the seam looks at the brightness of both lenses, and so does fusion. 40 frames of the same clips; how much the shift at the seam changes from one
frame to the next, rms in pixels of the lens (median of the frames):

| | light steady | lamp, stitch sees it as filmed | stitch sees it corrected |
|---|---|---|---|
| optical flow, X6 | 0.17 | 0.38 | 0.20 |
| optical flow, X4 Air | 0.48 | 0.55 | 0.51 |
| optical flow, X5 (25 fps, 120 Hz) | 0.97 | 2.16 | 1.01 |
| AI stitch, X6 | 0.37 | 1.08 | 0.93 |
| AI stitch, X4 | 0.47 | 0.49 | 0.48 |
| dynamic, X6 | 0.002 | 0.015 | 0.002, but one jump of 1 px |
| dynamic, X4 | 0.036 | 0.035 | 0.035 |
| dynamic, X4 Air | 0.22 | 0.34 | 0.25 |
| dynamic, X5 | 0.19 | 0.27 | 0.21 |

Fusion's colours moved 1.13 % a frame with the lamp and 0.32 % corrected on X6, 0.28 and 0.25 % on X4. So all of them get the corrected pictures. That costs 60 to 240 ms a frame, by camera.

## Our clips

X6 (indoors, daylight and LED spots, 30 fps) is the only one where the camera noted flicker. No bands are visible in its frames; 100 Hz scores 0.19, and 120 Hz
cannot be told from the scene. What does change there is a ceiling fan, whose blades come back every third frame, just as 100 Hz bands do; `auto` is not fooled by it. The SDK's deflicker changes its rows by 0.3 to 0.4 % (14 frames, against a compressed export without it): it averages noise there, no bands.
The Madeira clips (50 Hz country): of 51, 38 were searched for 100 Hz with an earlier detector on their small previews, and none stood out. Of the rest one has no exposure data and
12 were exposed below 1/2500 s, in daylight; those were not searched.

## What else there is

| | how | licence | verdict |
|---|---|---|---|
| ffmpeg `deflicker` | one gain for a whole frame | LGPL | does nothing against bands (12.0 before, 12.2 after) |
| mean of 3 frames (`tmix`) | 100 Hz at 29.97 fps nearly cancels | LGPL | bands gone, but smears whatever moves: 16 % error per pixel, on clean clips too |
| [one frame, sinusoid of known frequency](https://patents.google.com/patent/US7298401B2/en) (Baer; listed as expired) | fits the bands to the row means of one frame | - | cannot tell bands from the scene: 12 to 18 % left; 3 to 42 % added to clean frames |
| [BurstDeflicker](https://github.com/qulishen/BurstDeflicker), NeurIPS 2025 | Restormer on 3 frames, 8 M weights, 512x512 | code Apache-2.0; for the weights and the data none is stated separately | row error 12.4 to 4.7 on X4 (4 frames; ours 1.8), 12.2 to 8.2 on X6 (5 frames, mostly too bright; ours 1.8), step 20.7 to 2.7 (ours 2.0); 25 to 34 s for one 512x512 picture on two CPU threads |
| [All-In-One-Deflicker](https://github.com/ChenyangLEI/All-In-One-Deflicker), CVPR 2023 | an atlas trained for every video | code Apache-2.0; weights not stated | not run: CUDA, about 10 000 iterations for 80 frames; not made for bands |
| [RIFLE](https://github.com/libozhu03/RIFLE), [VDFP](https://arxiv.org/abs/2605.21079) | diffusion | RIFLE: none stated; VDFP: not released when written | not run: for photographed screens |

No training is needed: the time stamps give what a network would have to guess.

## When it works, when it does not

- Bands that jump from frame to frame (beat of 3 Hz or more in the table above): found and removed without being told.
- Bands that stand or crawl (120 Hz at 29.97 or 59.94 fps, 100 Hz at 25 or 50): a scene stands and crawls too, so `find` does not look for them.
  With `--deflicker 60` or `50` they are fitted as one lamp of one phase and colour. That works through the camera's own movement, weakens them to a
  quarter or a half, and leaves a wrong slow shading on a clip that has no such light. Only for clips where the bands are seen.
- An exposure of whole pulses has no bands, and the fit has nothing to find.
- Lamps with very short pulses (dimmed LEDs) have more than 5 harmonics: about a quarter of the swing stays.
- Not covered: brightness that jumps for other reasons (exposure steps, timelapse). ffmpeg's `deflicker` filter evens out whole frames.
- Clipped rows and rows without light cannot be brought back.
- The gain is fitted on the encoded values, not on linear light, so very dark and very bright parts of the same wall keep a small rest.

