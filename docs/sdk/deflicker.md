# Deflicker (`-enable_deflicker`)

Part of [what the SDK does](README.md); step 13d of the overview. Ours: `deflicker` (when it acts), `sdkdeflicker` (the filter), `sdknet.Motion` (its
network, run by the user's own copy of the SDK). **Exact.** Option `--sdk-deflicker`; it needs `--sdk` or `INSTANT_SDK`.

Takes out the flicker of lamps. Only in video exports, and only where the camera itself noted flicker.

Off by default in `instant` (the user, 2026-12-27): it averages over neighbouring frames and smears what moves. On the X6 clip, which shows no lamp
flicker, the movement at a ceiling fan falls from 21 to 3 levels a frame and its five blades become about ten pale ones.

## When it acts

`VideoExportImp::ConfigDeflickerParam` (0x4ff2cf0) asks `GetDeflickerIntervalsInRange` (0x5000630, `GeteDeflickerRanges` 0x4fffa60). These come from record 29 of the
trailer, 9 bytes an entry: u64 time in µs, u8 flicker on or off.

1. Time of an entry: `(t - first_frame_timestamp) / 1000` ms. Entries before the clip are skipped.
2. An interval starts 5000 ms before the entry that says on (at 0 at the earliest) and ends at the next that says off, or with the clip.
3. Intervals less than 200 ms apart are joined.

Without an interval the log says `no flicker intervals detected, clip deflicker not configured` and nothing changes. Of our clips
only X6 has one; X4 Air, X5 have records that only say off, X4 has none.

With a 10 bit clip the option makes the video a 10 bit H.265 one.

A frame is filtered if its time, `n * 1000 / rate` ms, lies in an interval, both ends included (`RealProcess` 0x50f90b0). Every interval is filtered by itself, as
if the clip were cut there. At its end, two things of the SDK are easily missed:

- **It loses a frame.** The first frame after an interval makes the filter give out what it still holds, and is then forgotten: the encoder never gets it. The time
  stamps of the others stay, so the picture before it is shown twice as long and the sound still fits. Our video has a constant rate, so we give that picture twice:
  the same is seen at any time, but there is one picture more in the file than in the SDK's.
- **It needs 4 frames.** With an interval of 1, 2 or 3 frames the export of the SDK stops with an error. instant says so before it begins; this also holds for `--start` and `--count`.

## What it does

`fcp::DeflickerAlgoFilterWin` (`Process` 0x50f9e50) with `bcv::Deflicker` (`Open` 0x5bf6350), mode 2, `DeflickerCpu::Deflick3` (0x5c1c230), after the video denoiser, on the YUV
planes with 8 bits or 10 (as 16: value * 64). In short: each frame is averaged with the one before and the one after, both moved onto it. The motion comes from a
network, and as flicker would mislead it, it gets pictures in which the flicker is already averaged out over four frames.

1. **Small pictures** (`SrcImageEnque` 0x5c18030). Luma to 960x544, area mean; 16 bits to 8 (`* 255 / 65535`); that to 120x68, area mean.
2. **First motion** (`GenerateInterpMaps` 0x5c09b30), between frames i and i+3: OpenCV's DIS flow, preset medium, on 120x68, enlarged to 960x544 bilinearly. The SDK has OpenCV
   4.7, where the refinement's epsilon is fixed at 0.001; newer ones have a setting for it, with 0.01 as default.
3. **In between** (`GenerateMap2` 0x5c03080), for i+1 and i+2: every pixel of i goes 1/3 and 2/3 of the way (`flow * 8/3` and `* 16/3`, as the flow is in pixels of 120x68), rounded;
   the last one to arrive counts. Holes are filled from the middle of the picture outwards, from the nearest known places left, right, above and below by distance, filled
   ones included; a hole for which one of the four is missing has weight 0. The weights are eroded by an ellipse of 7x7 and averaged over 7x7. Frame i is drawn at those places.
4. **Steady pictures** (`MergeInterpImages` 0x5c15e40): `(own + a wa + b wb) / (1 + wa + wb)`, rounded, with a and b what the two frames before show at this time. The first frame has
   none and the second one.
5. **Move the neighbours** (`AlignImage` 0x5c086b0): the network gives the motion from the steady picture to the neighbour's, 240x136; scaled, enlarged bilinearly, plus the place itself,
   and the neighbour's planes are drawn from there, bilinear, edges repeated.
6. **Weights** (`GetMotionMap` 0x5c04b10): the network again, from the frame's own small picture to that of the moved neighbour. With m = |x| + |y|: 1 below 0.2, 0 from 1, linear in between;
   the least of 5x5, then the mean of 5x5. All of it times a factor for the whole picture, by the mean m of the tenth that moves most (counted in steps of 1/20, up to 200, and
   then divided by 40): 1 below 1.5, 0.5 at 2.5, 0.15 at 3.5, 0 from 5.5 on, linear in between. (The SDK counts in several threads without a lock, so a count could be lost. We never saw it.)
7. **Average** (`WeightMergeDeghost` 0x5c0c6f0): as in 4, with both neighbours. The weights are enlarged to the size of u and v, and from there to that of the luma.

The first and last frame of an interval have one neighbour. If the interval has exactly four frames, the SDK gives the second frame twice, the first time averaged with
the first frame only, and the first frame never; so do we.

The network runs four times a frame, in MNN 2.8.1 on the CPU, precision Low: two 8 bit pictures of 960x544 in, 2 floats for each of 240x136 places out.

## The network is not here

`models/deflicker_86ccba0d.ins` is encrypted. We do not break that. `sdknet.Motion` has the SDK's library open it in a process of its own and calls what the
SDK's filter calls, `bva::flow::UPFlowContext::Estimate` (0x586b210), with the settings of `DeflickerWrapper::Open` (0x5ea43b0). Pictures go in, motion comes out; nothing else is
looked at. How this works and what to keep in mind: [defringe and colour plus](defringe-colour-plus.md). `sdkdeflicker.step` takes any function with the same arrays instead.

## Compared

The SDK repeats itself here: two normal runs and one on a single core gave the same bytes. (With `-enable_denoise` it only does on one core, see [denoise](denoise.md).)
All at 1024x512 with template stitch, as the encoder gets the pictures unless noted, without a differing number:

- the network in its own process against the SDK's own run: 18 runs, every bit of the motion;
- the X6 clip, 14 frames, 10 bit; the same with denoise and the exposure, saturation and warmth sliders, the SDK on one core;
- its whole export, every decoded frame (325), SDK and instant both on one core;
- **forced**: the clip's intervals replaced in the running SDK under gdb, by frames 2 to 5 and 7 to 13: X6, 10 bit, and X4, 8 bit, 18 encoder frames each. No clip of ours has 8 bits and
  flicker, or an interval that ends before the clip.
- the X6 clip with the [AI stitch](ai-stitch.md), 14 frames;
- at 5760x2880, 5 frames of the X6 clip.

**Time** of a 5760x2880 export of the X6 clip, 10 bit H.265, template stitch, on a busy computer (load 9 to 13, so only roughly): 0.85 s a frame without, 2.6 with
deflicker, 2.2 with denoise and deflicker. Of the filter's own 1.9 s, 1.1 are the four runs of the network and 0.5 moving the neighbours.
