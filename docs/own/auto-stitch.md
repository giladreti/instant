# The stitch that stops in time

Our own, opt-in: `--stitch auto`. Code: `src/instant/autostitch.py`; tests: `tests/test_autostitch.py`. It is the optical flow stitch, held back at the places
where it would draw a dark line through something near. Everywhere else it is that stitch to the last bit.

## Where the dark line comes from

Not from a wrong flow. On the bridge clip (X4 with lens guards, `..._044`, frame 300) the flow finds the same move in both directions, about 9 columns of the
strip or 3.3 degrees, and the halves of the hand fit. But the two lenses do not share that much picture:

- Straight down, the usable parts of the lenses (the SDK's own fisheye masks) overlap by only about 6 columns, 2 degrees: the left lens is good up to column 31, the right one from 25.
- To close 9 columns, the left lens is read at column 34 and the right one at 25 or less in the middle of the seam. Past its end the left lens shows a sharp dark
  line, then a mirror image; the right one shows dark, blurred parts of the camera. Another clip (`..._086`) has the same line at the same columns, so it belongs to the camera and
  its guards, not to the scene.
- Both masks are then 0, and the SDK's weights fall back to the plain ramp, as if both were good (`alpha.refine`). So the line is drawn at full strength.

Each lens drawn alone with the moved maps shows it: both end before they meet. The template stitch does not move anything, so it always stays inside the 6 columns.
Whatever has to move by more than the lenses share cannot be closed: it is either seen twice or has a gap. The SDK's AI stitch has the same line.

## Which sign tells good from bad

One frame each of seven clips. Bad: 110 rows of the seam where the line can be seen, on two clips; good: the rest of those two away from the bottom, and all of five clips without a line.
Right: how many good rows are taken along when a limit catches 9 of 10 bad ones.

| Sign | separates (0.5 = chance, 1 = always) | good rows taken along |
|---|---|---|
| neither lens has a picture where the moved seam reads | **0.999** | **0.0%** |
| the strips still differ after the move | 0.969 | 4.5%, 13.5% on one harmless clip |
| the flow is large | 0.953 | 4.1%, but 31% on the phone, which optical flow does well |
| neighbouring rows move differently | 0.857 | 30% |
| folded or stretched | 0.850 | 47% |
| differ after the move against before | 0.834 | 47% |
| flow there and back do not cancel out | 0.812 | 46% |

The first sign was found on these two clips. It then pointed at a third, `..._048`, where optical flow does draw a dark line, across a face. It also fires where nothing is wrong to the eye, such as on
plain ground straight down; holding back changes little there.
The flow's largest allowed distance, 60 columns, was never near: the largest seen was 15.

These signs say nothing about a flow that is really wrong. No such place was among the scenes, so `auto` does not claim to find one.

## What it does

Per frame, after the flow and before the lens maps are shifted (`optflow.Seam.follow`, which does nothing in the other stitches):

1. The lens masks are read along the strip.
2. For each of the 1080 rows, the largest share of the flow, in steps of 1/16, at which every point in the middle 7 degrees still has a lens with a mask of 0.8 or more. Where even the template stitch has less, its value is the limit.
3. The strip's ends are the same place twice; both take the smaller share. Along the seam the share changes over 21 rows (8 degrees), never above what step 2 allows.
4. From frame to frame it falls at once and rises by at most 0.05.
5. The flow is multiplied by it. The flow's own memory is not touched.

The limit of 0.8 was chosen by eye: at 0.5 a faint line is left, at 0.95 the flow is given up entirely there.

## What came out

Flat views with all defaults, template, optical flow and `auto` side by side:

| Scene | Against optical flow |
|---|---|
| X4, hand on the bridge | the dark line is gone, the hand looks as with the template stitch |
| X4, hand below the camera on the boat | the line is gone; a small light thing beside it is a little doubled |
| X4, face below the camera | the line across the face is gone; the edge of the helmet's peak stays soft, as with the others |
| X4, phone in a hand | the same: no pixel differs by more than 8 levels |
| X4, thin post | the same; only the hand at the edge of that view changes, for the better |
| X5, motorbike | a draw: two notches are smaller, the edge of the black clamp is softer |
| X4, people further away | the same to the last bit |
| X4, plain ground straight down | cannot be told apart |

Where `auto` holds back, [image fusion](../sdk/README.md) measures the colours at a slightly different seam, so other parts of such a frame can change by a few levels, too.

No flicker over 36 frames in a row of the two hands: at the places held back, the brightness jumps from frame to frame by 18.1 and 4.9 levels on average, with
optical flow by 19.0 and 5.6, with the template stitch by 17.7 and 4.7. Most of that is the view moving. The share itself moved by 0.2 at most between two frames.

It adds 11 ms a frame where nothing is held back and 21 ms where something is (median, on a busy computer).

Three X4 photos were compared with optical flow: only places near the seam below the camera change, and in the two that were looked at closely neither version is better.

Not tried: X4 without guards, X5 and X6 with one, and dive cases.
