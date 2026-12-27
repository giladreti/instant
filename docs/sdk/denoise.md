# Denoise (`-enable_denoise`)

Part of [what the SDK does](README.md); step 13c of the overview. Ours: `denoise` for pictures, `blockdenoise`, `blockflow` for video. **Exact.**

The option switches on two different filters: a guided filter within one picture for picture exports, and an average over up to
seven frames for video exports. Neither uses a neural network.

## Where they stand

- Pictures: stitch, colour plus, defringe, **denoise**, colour sliders.
- Video: stitch, colour plus, defringe, colour sliders, first YUV picture (GL program 36/39), defringe again (X4 Air, X5, X6), **denoise**, deflicker, back to RGB (33), the
  YUV picture of the encoder (42/45). See [video export](video-export.md).

(From the order of GL draws and CPU filters in runs with all these options on, X4 and X6.)

With a 10 bit clip the option also makes the video a 10 bit H.265 one, as `-enable_10bit` does.

## Pictures: `SingleImageDenoiseCpu::ProcessImage` (0x6921440)

`CreateSingleFrameDenoiseFilter` (0x4fb9510) makes the filter, if the clip has raw exposure data. Two GL draws and work on the CPU
between them (`Init` 0x5510660, `Process` 0x550f0f0, `UpdateTextures` 0x54b3000):

1. The picture is read back as OpenGL has it, the bottom row first, and extended after its last row and column to a multiple of 10,
   mirrored with the edge pixel repeated. Pictures of 16 pixels or less pass unchanged.
2. RGB to YUV in whole numbers with 14 bit factors (`ConvertImageFormat` 0x6a98ce0).
3. Each plane on its own through `GuidedFilterMonoSelfLimited` (0x5cb8c70): reduced to a tenth (area mean); mean and variance over 7x7
   (radius 30 / 10); `a = var / (var + eps)`, `b = mean - a * mean` (`CalcuSelfGuidedFilterAB` 0x5cbc630); both averaged over 7x7 again
   (`boxfilter` 0x5cb6b00), `b` rounded to a byte; both enlarged bilinearly; new value `a * p + b`, rounded.
   A pixel that would change by more than the limit keeps its old value.

   | plane | eps (of 255²) | limit |
   |---|---|---|
   | Y | 1.5e-4 | 6 |
   | U, V | 1e-4 | 2 |

4. Back to RGB, 14 bit factors again.

Nothing is carried from one picture to the next.

## Video: `BlockDenoise` (`fcp::BlockDenoisAlgoFilter`, `bcv::BlockDenoiseBase`)

A block matching average in the manner of MVTools, on the CPU because there is no Vulkan here. `ShouldApplyBlockDenoise` (0x4fa3de0)
lets it run for X3, X4, X5, X4 Air and X6, unless the footage was stabilised in the camera.

### Settings

`GetBlockDenoiseMapKey` (0x4fa41b0) picks one of the tables by camera, kind of video (file_group_info, field 1), width of both lens
images and `resolution_type`: `blockdenoise.table`. The tables (`GetBlockDenoiseMapping` 0x4fa4f20) are JSON in the library: by ISO a weight, the number of frames
each way (0 to 3) and the largest change. Between two ISO values they are mixed linearly (`GetSlerpParam` 0x6801b10, `GetParameter` 0x6801bf0).
Each has four curves by brightness, all constant: allowed difference x1 for Y and x2 for UV, largest change x1 for Y and x0.5 for UV.
`x4a_common` adds, from ISO 800, a guided filter on U and V after the average (`DenoiseChromeExt` 0x67bd5d0): the one for pictures with radius 10,
and with the plane shrunk to its nearest pixels instead of area means.

The ISO comes from record 9 of the trailer (48 byte entries: u32 ms, at byte 18 a u16; `(v >> 3) * 1.5625`), without its first 40
entries, linearly between entries at frame time `n * 1000 / fps` (`GetIsoPair` 0x4fa5f80, `GetISOValue` 0x50ed910). Below 100 it is
taken as invalid and replaced by the nearest valid one (`correctInvalidISO` 0x50ec800).

### Per frame

1. YUV of limited range is spread to the full range in whole numbers, rounded half away from zero (`ConvertYuvInputVideoToFullRange` 0x67bbef0), and
   back at the end (0x67bc5a0).
2. The motion search works on Y at half size, 8 bits (from 10: `v * 255 / 1023`, rounded down), and its halvings down to one block.
3. `bcv::BlockFlow` (constructor 0x6950050, `SearchMVs` 0x6991260) finds for each other frame of the window where each 16x16 block went:
   from the coarsest level down, guesses from the level before (`InterpolatePrediction` 0x6994930), the neighbours, their median, zero and the commonest vector
   (`EstimateGlobalMVDoubled` 0x6990c20); `PseudoEPZSearch` (0x69a8140) takes the best and refines it with squares of radius 1 and 2, on the finest level
   a square of radius 1. A new vector costs 50/256 more. A block with a sum of absolute differences above 40000 gets
   an uneven multi-hexagon search around zero (0x69a6bf0). Of its vertical line it tries only the points below, not those above. TBB halves a level into tiles of at most 4 x 8 blocks, but on one
   core only seven times (`auto_partitioner`; read from the running SDK: 128 tiles each for 45 x 90 and 90 x 180 blocks), so the tiles of the two finest levels of a 5760x2880 picture are larger. That shows only
   in a level's last row, whose blocks take a guess from above right instead of below right: it is new inside a tile, old across its edge.
4. `UpdateFlowWeight` (0x67bcf90): vectors and differences are interpolated to 16x16 blocks of the full picture; with difference `s` and limit
   `t` (by the block's brightness) the block weighs `256 (t² - s²) / (t² + s²)`, or 0 from `t` on. For the next frame each way the limit is 1.25 times larger, falling to 1
   for the farthest along a raised cosine (`UpdateRefData` 0x67bd360).
5. `StackLuma`, `StackChroma` (0x67cd120, 0x67caa70, 10 bit: 0x67d3f90, 0x67d1890): each pixel is the weighted mean of itself (256) and its
   counterparts, each with the smaller of its block's weight and a weight by the pixel's own difference
   (`UpdateStackWeightTable` 0x67bf9b0). Then the change is limited.

### State, and the ends

The window holds up to 7 input frames (always the inputs, never results). Output comes three frames late; at the
end of the clip the rest is written with the shorter window (`DenoiseEof` 0x52cef60), and so are the first three. The last picture, which an export has
twice, comes twice in the output but not in the window. A frame whose ISO asks for a radius of 0 is copied.

### The SDK does not repeat itself

A tile's guesses read vectors of the tiles beside it, and TBB runs tiles at once, so the result depends on timing. Two normal runs of the SDK on
the same X4 clip differ: in frame 2 9489 of 524288 Y samples (by 6 at most), 1194 of 131072 U and 1175 V. Held on one core (`taskset -c 5`) every run gives the same
bytes. That order, TBB's own for one thread, is what `blockflow` follows: every result is one the SDK can give, and it is the same each time.

## In instant

**Pictures**: `kernels/denoise.cl`, a pass after the stitch like the colour sliders (`denoise.passes`). `denoise.picture` is the same on the CPU, for
the tests. The enlargement in step 3 is Intel IPP's, which differs from OpenCV's own code in the last bits: positions in double, then `a + (b - a) t` with one
rounding, across and then down. OpenCV without IPP gives 5 to 9 wrong pixels in a 1024x512 picture.

**Videos**: `kernels/average.cl` does the averaging, the search stays on the CPU. Two ffmpegs (`detour`): the first renders up to the first YUV picture and
writes it into a pipe that the second reads, and its Y at half size to instant; instant sends vectors and weights to the second, which
averages seven copies of the stream, each a frame later than the one before (`program_opencl` keeps no state between frames).

- The search depends on its own order: each block starts from the results of its neighbours, and the limit for a bad block grows with how many there were.
  Few blocks could be searched at once, so it is not on the GPU.
  Its sums of differences use SIMD instead.
- `x4a_common` above ISO 800 needs the chroma filter; such exports use the CPU for all of it (`blockdenoise.denoise`).

### Time

Milliseconds a frame at 5760x2880, template stitch, X4 unless noted, i7-1165G7 with its own GPU, while other work ran on the computer (so only roughly comparable):

| | Before | Now | Without denoising |
|---|---|---|---|
| Pictures | 5632 | 215 | 156 |
| Video | 1888 | 537 | 148 |
| Video, X6, 10 bit | - | 716 | 145 |

Since then the search and weights take less than a third of the processor time below ([speed](../speed.md)). At the time of the table: motion search and weights for six pairs of frames 221 on six threads (one pair 57 on one; 111 before),
pyramid 56, averaging 21 (on the CPU, with the search, 791). The rest is copying between the ffmpegs.

## Checked

At 5760x2880, template stitch, the SDK on one core: 0 differing values on X4, X5 (second clip) and X6 (10 bit), encoder input, 6 frames in a row (`tests/test_full_size.py`).
The vectors of three pairs of frames of the X4 clip were also compared at that size, on all seven levels, and the order of the tiles.

At 1024x512, template stitch, 0 differing values in all of these:

- Pictures: 12 frames of each of the six clips, from the clip to the PNG.
- Videos, as the encoder gets them, the SDK on one core: 14 frames of each clip, and all 87 of one X5 clip.
- With colour sliders: X4 (8 bit) and X6 (10 bit), 12 pictures and 14 video frames each.
- A whole X6 export, SDK and instant both on one core: all 325 decoded frames, 10 bit H.265.
- **Forced under gdb**, as no clip of ours leads there: the tables `common`, `x5_pure`, `x5_low`, `x6_low` on the X4 clip, with an ISO from 100 to 6400 that changes with every frame.
  Likewise `x4a_common` with its chroma filter, and the search for bad blocks, with the limit for a bad block lowered from 10000 to 300 (x4 inside),
  as an ordinary clip never gets there. `x4a_common` was also forced on the X6 clip, for 10 bits. 14 frames each. (gdb missed one
  frame of the SDK's in two of these; the frames were paired without it.)
  The numbers of all twelve tables were compared with the JSON in the library.
