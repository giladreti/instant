# Optical flow stitch

Part of [what the SDK does](README.md); step numbers are those of the overview.

## 12. Optical flow stitch

It uses the same draw call as the template stitch. Only the lens maps near the seam change, and with them the weights.
Everything below runs once per frame on the CPU, for X4, X5, X4 Air and X6 (camera codes 71, 113, 131, 193).

1. **Strip coordinates** (`strip_to_sphere`, once). The seam is unrolled into a strip of 1080 rows by 60 columns. The rows cover
   400 degrees (-200 to 200), so both ends overlap by 40.
2. **Strip lens maps** (`lens_strip`). The frame's lens maps are sampled at those coordinates. From the first jump of more than
   0.005 in u away from the middle column outwards, the map is set to -20.
3. **Strip pictures** (`picture_strip`). Luma is sampled at 180x3240 and averaged 3x3. 10 bit samples are scaled by 255/1023 and
   clamp at the picture's edge. The 8 bit reader writes 0 where u or v is not positive.
4. **Brightness** (`balance`, X4 Air and X6 only). Both strips are halved. For each row the mean of the middle half of the values in
   the 8 rows around it is compared, and the difference is added to the darker lens. The rectangles come from the first frame's mask.
5. **Blur**: 5x5 Gaussian, sigma 0.8, 8 bit fixed point.
6. **Mask** (`strip_mask`, `trim`). Pixels valid in both lenses, eroded 9x9; in the first and last fifth of the rows also limited to a
   usable field of view per angle (`calcPhiRadiusTableV6`). Later frames repeat only that limit, on the same buffer. Behind a lens guard or dive case
   [only the middle columns count](accessories.md).
7. **Flow in both directions** (`fdsflow.Flow`). A two-level inverse search on 8x8 patches every 3 pixels, with a temporal median over
   three runs and a full search every tenth run.
   - The first frame runs it three times, later frames once.
   - Later frames compare the strips with a running average (30% new). Where fewer than a fifth of the neighbouring
     pixels moved by 10 or more, the flow becomes 2% new and 98% the last frame's (`updateFlowUsingMotionPyramid`).
   - Rows with little displacement in either direction are remembered for the next frame.
8. **Closing the ring** (`close_ring`). The rows within 1 degree of -180 and 180 are blended so both copies agree.
9. **Shifting the maps** (`shift`). For grid points inside a 16 degree wide seam, the strip position moves by `(1 - weight) * flow`
   and the lens map is read there again. Where that gives no valid position the point is left as it is. Without FlowState the SDK
   writes every frame into the same maps, so such a point keeps the value of an earlier frame. The seam weights (steps 5 to 7) are then computed from the shifted maps.

After the shift, `MergeUVMap` treats points outside a lens like all others: u is halved, and moved by a half for the right lens.

State carries over from frame to frame, so a frame depends on where the run started. In image export the SDK runs only the frames
that were asked for and starts from scratch at the first one. `instant frames --start` does the same.

Two resizes in the SDK go through Intel's IPP, which interpolates as `a + (b - a) * f`; OpenCV's own form differs in the last bit.
