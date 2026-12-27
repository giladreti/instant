# Image fusion

Part of [what the SDK does](README.md); step 12b of the overview. Ours: `src/instant/fusion.py`.

`-enable_stitchfusion` evens out the colours of the two lenses at the seam. It changes neither the seam nor the lens maps: it makes one
200x100 map of gains per lens (`leftFusionMap`, `rightFusionMap`), which the shader applies to the lens's colour before blending.

It works with **every** stitch. The log says it does not apply to the template stitch and is ignored, but
`DynamicStitchDoubleFisheyeStitchObject::UpdateMediaTextures` calls `StitchFusionImpl::Process` (0x6003840) there as well, and the
gains reach the shader. That is why a template run with the option differs from the plain one. The stitch only matters through the
lens maps, because the band is read where the (moved) maps point.

## Per frame (`bcv::FisheyeImageFusionCpu`, algorithm "mgp")

1. **Lens maps** (`SetFish2SphereMap` 0x64f2440): the merged map, split again: left `(2x, y)`, right `(2(z - 0.5), w)`.
2. **Band** (0x64f1d40): the sphere is given a quarter turn so that the seam becomes its equator; the lens maps are read there for rows 48 to 51.
3. **Colours** (`InterpRemapToBGR<3>` 0x64faee0): the band's map is refined to 800x16 points, y, u and v are read bilinearly there and
   converted to BGR in fixed point (BT.709, BT.2020 or, for any other tag, BT.601; video or full range). 10 bit pictures are shifted up to 16 bit. A point without a
   picture keeps the previous frame's colour.
4. **Has anything changed?** (`CheckIfUpdateRatioMap` 0x64f4150): the mean colour of three parts of the band, per lens. The parts
   are 66 columns wide, a third of the 200 columns of the map, but are cut from the picture of 800: only its first 198 columns, the
   first quarter of the seam, are watched. Unless one of them moved
   by more than 3 (of 255; 771 of 65535) since the last calculation, the old gains stay.
5. **Correction** (`GetRatioMapFast` 0x64be270), on the band reduced to 200x4 and 8 bit:
   1. The band's edge rows are repeated outwards and 6 columns are repeated at each end.
   2. `GetMaskNcc` (0x64d0ec0): pixels whose 3x3 surroundings correlate above 0.96 and differ by less than a limit (see below).
   3. From the sorted differences of those pixels a range and a tolerance; differences outside get less weight, or none.
   4. `globalSeamLeveling` (0x64cb2a0): for each of Y, Cb and Cr a least squares system over 12 rows of each lens, 4 of them shared.
      Neighbours in a lens get similar corrections (weight 0.1); at the same place the corrections differ by the measured difference.
      Eigen's conjugate gradients in float32 (0x64c5a90), tolerance 1e-4, at most 100 rounds the first time and 5 to 25 later.
   5. Gain = `(corrected + 255) / (original + 255)` (`ComputeIntensityRatioMap` 0x64e2f50), extended away from the seam, set to 1 beyond
      it and blurred 3 across, 11 down (0x64dc0f0).
6. **Back** (`InverseRemap` 0x64bdee0): the gains are turned back to the sphere and are 1 outside 20 rows around the seam.

The limit of 5.2 is on the mean square difference: 6400 on the X5, X4 Air and X6, none on the X4. On the X5 and X4 Air it is dropped
when it removes at least half of the pixels. The algorithm's camera numbers are 20 (X4), 22 (X5), 23 (X4 Air) and 27 (X6), read from the
running SDK. A camera 26 has a limit of 3600 and mixes new gains as `0.64 * old + 0.36 * new`; none of our clips is one, so it is left out.

The shader reads the maps bilinearly with the coordinate as it is, not moved by half a texel as for the lens maps, and computes
`(colour + 1) * gain - 1`. That is not `colour * gain`: it also lifts black.

## State between frames

The means and gains of the last calculation, the tolerance (`0.98 * old + 0.02 * new`), the solver's last solution as its next start,
the last colour of points without a picture, and one row of the left gains (row 40), which the SDK never resets before it blurs over it.
A jump of more than 300 ms in the time stamps resets all of it; that does not happen in a run of consecutive frames.

## Checks

- Every step above against values from the running SDK: first frames on the X4, X4 Air, X5 and X6, and one later calculation on the X4.
- The textures of 19 draws (`tests/test_textures.py`): lens map, weights and both gain maps, 0 different values.
- Whole frames at 1024x512, 0 different pixels, 14 consecutive frames each: with the template stitch on six clips, with optical flow and
  with dynamic stitch on the X4, X4 Air, X5 and X6, from later starts on the X4 and X5, and without FlowState on the X6 and X4 Air.
  In such a run the gains are calculated up to 13 times.
- Exports with dynamic stitch and fusion: 12 frames as given to the encoder, 0 different bytes, on the X4, X4 Air, X5 and X6, and on the
  X6 with `-enable_10bit`.
- 5760x2880, encoder input, 6 frames in a row (`tests/test_full_size.py`), 0 different bytes:
  with optical flow on the X4, X5 and X6 (10 bit), with dynamic stitch on the X4 and X4 Air. The template stitch with fusion was not compared at that size.
- Copies of an X4 and an X6 clip with BT.601, BT.2020 and Display P3 tags: 0 differing pixels on their first frame (`tests/test_colour_space.py`).
- Not checked: 10 bit full range and 8 bit video range clips (we have none; those colour factors were only read).
