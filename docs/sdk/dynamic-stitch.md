# Dynamic stitch

Part of [what the SDK does](README.md); step 12a of the overview. Read [optical flow stitch](optical-flow.md) first.

`-stitch_type dynamicstitch` runs the same per-frame function as the optical flow stitch, `SeamlessBlenderImpl::getOpFisheye2SphereMap`
(0x5a2c6b0), with flow type 4 (field 1008). The flow comes from block matching (`ins::DynamicSticher`) in place of the inverse search.
Ours: `src/instant/dynamic.py`; the shared steps are in `optflow.py`.

## What differs from the optical flow stitch

- **Strips**: the same coordinates, lens maps, pictures and brightness balance (X4 Air, X6). The 5x5 blur with sigma 0.8 is left out;
  instead the stitcher blurs both strips itself, 5x5 with sigma 1, on every camera but the X6.
- **Mask**: the left lens's mask loses its outer 8 columns, and the trim of the field of view starts 8 columns in (`skip`).
- **Behind a lens guard or dive case** (`needNarrowBeltForDynamicStitch` 0x5a0a440, `getMapAndAlpha` 0x5a37ea0) only the middle of the strip is looked at:
  `int(1080 * degrees / 400)` columns, 15 degrees (40 columns) for lens types 106, 107, 108, 115, 140, 141, 156 and 196, else 8 degrees (21 columns).
  Pictures, blocks and the brightness balance are computed on the narrow strip; both are halved for the balance to exactly half the columns,
  rounded down, bilinearly. There are three blocks (and one more at the edge) side by side instead of seven, the limits set per camera are left
  at the class's own (moves may point 0.87 apart instead of 0.99, any length), and the X6 blurs as well. The flow is spread over all 60 columns.
- **Flow**: one flow, left to right. The other direction is its negative.
- The ring is closed and the maps are shifted as with the optical flow, inside a 16 degree wide seam.

## The matching (`DynamicSticher::Run`, 0x59b0ee0)

The strip has 1080 rows of 60 columns. It is cut into 60 rows of blocks, 17 pixels apart; a block is 8 wide and 35 high.

Once, from the unstabilised lens maps (`Init` 0x59a3bf0): per row, how far each lens has a picture. Blocks stay inside the left lens's
part, the search inside the right lens's. Rows 1, 2, 3, 58 and 59 (near -180 and 180 degrees) are never used.

Per frame:

1. **Texture** (`CalcBlockTexRichness` 0x59a2c50): pixels where a Sobel edge exceeds 10 or the blur changed more than 8. A block needs
   more than 5 of them.
2. **Candidates** (`CoarseBlockMatching` 0x598f150, `CalcPossibleMatches` 0x5990640): each block is looked up in a window of 60x52 with
   normalised correlation. A place above 0.8 is carried on to the blocks beside it, within half of half a block's width (2 pixels), and the run becomes one candidate:
   mean move, mean likeness, and a rank of `0.2 * width + 0.3 * agreement + 0.5 * likeness`. Moves that are too long, too steep or go
   too far right are dropped.
3. **First frame** (`FilterDisRegions` 0x59a1420, `ExpandDisparityRegions` 0x59a96a0): the best candidate of every row; stretches of one
   or two rows are dropped; the others grow along the seam through candidates that move alike; where two stretches overlap and disagree
   by more than 1.48 degrees, the better one wins (`ProcessOverlapDisparityRegion` 0x599d9a0).
4. **Later frames**
   - `DetectStaticRegion` (0x599d1a0): rows followed for 9 of the last 10 frames with a steady likeness count as still.
   - `CheckImage`: every row's block is compared with where it moved to last time. Above 0.8 it is followed, otherwise lost.
   - Rows lost once (still rows: three times running), and every 20th frame all rows that are not still, are matched again and
     filtered against their neighbours (`FilterMatchesForReMatch` 0x59acbc0). Rows that fail three times are cleared.
5. **Flow** (`UpdateFlowMapAveForMergedPtdis2`): the rows' moves, linear between rows, averaged with the previous frame's, on a grid of
   108x6 that is then enlarged to 1080x60. Its outer columns are 0, so the flow fades out across the strip.

State between frames: per row the match, its last ten results and likeness, the failed and still flags, the previous moves, and the
frame count. As with the optical flow, a run starts from scratch at its first frame.

## Last bits

- The correlation goes through IPP's DFT. OpenCV 4.11.0.86 (and 4.7.0.72, 4.10.0.84) give the SDK's values, 4.12 and later do not, so the
  version is pinned. IPP picks its code by processor; whether another processor changes the SDK's own result was not tested.
- The likeness of a single block is summed in float32, one product at a time.

## Checks

Matching, tracking and flow were compared with values taken from the running SDK on 124 frames, the strips and flows on six clips.
Whole frames at 1024x512 differ in 0 pixels (`tests/test_end_to_end.py`, `test_other`): at least 14 consecutive frames from the start of
each of six clips (X4, X4 Air twice, X5 twice, X6), 14 from a later start on the X4 and X5, and 14 without FlowState on the X6 and X4 Air.
Behind lens guards and dive cases 0 pixels differ either (`tests/test_accessory.py`): three consecutive frames for types 9 and 11 on X5 and X6
and X4 Air, and types 10 and 11 on X4. Photos: `tests/test_photo.py`.
At 5760x2880, without a difference: X4, X5 and X6 (10 bit), encoder input, 6 frames in a row (`tests/test_full_size.py`).
Exports together with [image fusion](image-fusion.md): see there.
