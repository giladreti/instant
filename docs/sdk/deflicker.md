# Deflicker (`-enable_deflicker`)

Part of [what the SDK does](README.md); step 13d of the overview. Ours: `deflicker`, only when it acts. **The filter is not rebuilt: its model is encrypted.**

Takes out the flicker of lamps. Only in video exports, and only where the camera itself noted flicker.

## When it acts

`VideoExportImp::ConfigDeflickerParam` (0x4ff2cf0) asks `GetDeflickerIntervalsInRange` (0x5000630, `GeteDeflickerRanges` 0x4fffa60). These come from record 29 of the
trailer, 9 bytes an entry: u64 time in µs, u8 flicker on or off.

1. Time of an entry: `(t - first_frame_timestamp) / 1000` ms. Entries before the clip are skipped.
2. An interval starts 5000 ms before the entry that says on (at 0 at the earliest) and ends at the next that says off, or with the clip.
3. Intervals less than 200 ms apart are joined.

Without an interval the log says `no flicker intervals detected, clip deflicker not configured` and nothing changes. Of our clips
only X6 has one; X4 Air, X5 have records that only say off, X4 has none.

With a 10 bit clip the option makes the video a 10 bit H.265 one.

## What it does

`fcp::DeflickerAlgoFilterWin` (`Process` 0x50f9e50, `RealProcess` 0x50f90b0) with `bcv::Deflicker` (`Open` 0x5bf6350), after the video denoiser, on YUV. A neural
network estimates motion at 960x544 (`RunAIFlowFn` 0x5c008d0), neighbouring frames are aligned to it (`AlignImage` 0x5c086b0) and merged by block (`BlockMerge` 0x5c05650).
Parameters here: 50 Hz, mode 2.

The network runs in MNN, on the CPU, with precision Low, and it repeats: two normal runs of the SDK and one on a single core gave the same bytes for 14 frames of the X6 clip. A rebuild could
therefore be exact.

## Why it is not in insv

The network is `models/deflicker_86ccba0d.ins`, and that file is encrypted: `MNNPipeline` (0x58a0500) passes it to
`bva::ModelDencrypt::DecryptModel` (0x58aa7c0) before MNN sees it. We do not break that protection, so the network is not available to us, and
without it the filter cannot be rebuilt.

`insv video --deflicker` works out the intervals (`deflicker.intervals`). Where the SDK would change nothing, the export goes on, the same as the SDK's; where it would, insv stops and
says why, rather than leave out the filter silently.
