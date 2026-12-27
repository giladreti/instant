# AI stitch

Part of [what the SDK does](README.md); step 12c of the overview. Everything but the network is in `src/instant/aistitch.py`; the network
runs in the user's own copy of the SDK. Use: `--stitch sdk-ai` with `--sdk FOLDER` or `INSTANT_SDK`.

`-stitch_type aistitch` is `SeamlessBlenderImpl` with flow type 7, the class of the [optical flow stitch](optical-flow.md). The log
shows model version 1 asked for and 4 used, run by MNN 2.8.1 with OpenCL in low precision.

## The network

`model_clean_video_v2_5_1_20260616.ins` in the SDK's `models` folder is encrypted (AES-256, `bva::ModelDencrypt::DecryptModel`,
0x58aa7c0), like its other `.ins` files. The library opens it itself; the file was not decrypted and nothing of the network was read
from memory, only its input and output arrays.

`sdknet.Flow` loads `libMediaSDK.so` in a process of its own and calls two functions it exports:

| | |
|---|---|
| `arvrender::CreateFlowEstimator(path, 1, true, version&)` (0x615ab70) | as `StitcherImpl::SureInitFlowEstimator` calls it; sets the version to 4 |
| `bva::flow::AIFlowV2Context::EstimateWithMask` (0x5879020) | runs it; the function behind it is `MNNAIFlowV2::EstimateWithMask` (0x5870fe0) |

- In: uint8 (4, 544, 64), the left and right strip and a mask for each. Out: float32 (2, 136, 16, 2), the flow left to right and right
  to left, in the network's pixels.
- It depends on nothing but its input. Asked twice for the same strips it gives the same bits, two runs of the SDK gave the same bits,
  and so did this process compared with the SDK's own run, on three frames of an X6, X4, X4 Air and X5 each
  (`tests/test_sdknet.py`). All on one graphics card; low precision OpenCL may round differently on another.
- `aistitch.Seam(..., network=f)` takes any other function with these arrays.

## Around it

What differs from the optical flow stitch, frame by frame:

1. The lens maps are read along a strip of 120 columns in place of 60. The pictures and masks are its middle 60.
2. The luma is sampled three times finer both ways (3240x180) and averaged straight down to 544x64 (`INTER_AREA`). No brightness balance
   and no smoothing.
3. The masks (`calcLineImageMask`) stay separate, one for each lens, and are not eroded. Those of the first frame are kept and only
   trimmed again on every later frame (`updateLineMask`). They go to 544x64 with linear interpolation.
4. The network.
5. `calcMaxFlowForAIflow` (0x5a0f860), once, from the first frame's masks: on the rows in the first and last 17% of the strip the flow
   may go no farther than 0.45 times the width that both lenses see; elsewhere 16.
6. `OpticalFlow::calcPureAIFlow` (0x61b64c0): where only one lens has a picture, the other's flow is its opposite. Where both have one,
   the two should be opposite across the seam: the longer one replaces the other (or, if both go the same way by more than 1, the one
   that goes outwards does), but only if it is itself at most 12 outwards and 1 backwards. Then the limits, the scale to strip pixels and linear interpolation to 1080x60.
7. At rest or on a bicycle, the flow follows the previous frame's (next section).
8. `blendFlow` with 2 degrees, as with optical flow.
9. `extendFlow` (0x5a0ea00): the 120 column flow. Columns 18 to 41 of the 60 are kept, all others repeat the nearest of these.
10. The maps are moved as with optical flow, but across 32 degrees in place of 16.

Without FlowState points that cannot be moved keep the previous frame's value, as in the other stitches.
[Image fusion](image-fusion.md) runs after it in the same way.

## Behind a lens guard, dive case or filter

The [accessory](accessories.md) changes the lens offset before all this. Three steps also look at the lens type:

- **Masks** (`calcLineImageMask`, 0x5a275f0): each lens loses columns at its own outer edge, the left lens the last ones and the right lens the
  first ones. With optical flow it is the left lens only, on both sides. How many: `(60 - int(1080 * (angle / 400))) / 2`, as there, but the angle is 15 degrees for
  106 and 108 and 10 for 115, 140, 141, 156, 196 and 197; the others have the same as with optical flow. The limit per angle starts at that column.
- **Farthest flow** (`calcMaxFlowForAIflow`): 0.29 in place of 0.45 for 147. For 198 and 199 the rows between the ends are limited too, with 0.7.

Everything else, the network with it, is the same.

## Photos

The steps are those of a clip's first frame, with these differences:

- The network is `model_clean_v2_6_c7d8e5f9.ins`, encrypted like the other and opened by the library in the same way, with version 214 in place of 1.
  It looks at strips twice as fine, (4, 1088, 128), and gives (2, 272, 32, 2).
- The limits of step 6 are in the network's pixels and grow with it: 24, 2 and 2 in place of 12, 1 and 1.
- The strip has 60 columns, the flow is not extended (step 9), and the maps are moved across 16 degrees, as with optical flow.

A lens guard and image fusion work as for clips.

## At rest and on a bicycle

After each frame `SeamlessBlenderBase::setQuaternionOfFlowstate` (0x59e9be0) gets the camera's quaternion in the middle of that frame.
If none of its four numbers differs by 0.001 or more from the one before, the next frame counts as "at rest". Frame n therefore looks
at frames n-1 and n-2, and the third frame is the first that can be. Without FlowState the quaternion never changes, so everything from
the third frame on is at rest.

A clip that the SDK takes for a bicycle ride is "at rest" from the second frame on, whatever the camera does.
`PrecomputeStabilization::CalcBikeFrequency` (0x60bebe0) decides it from the acceleration in the gyro record: for each axis the
strongest frequency of the whole record (the middle 200,000 samples if there are more), read as 1000 samples a second. One between 10
and 250 Hz is enough. The log says "is Bike:1". One of the six clips here, an X5's, is such a clip; without FlowState the test is not made.
A night flag could switch all this off, but MediaSDK never sets it (seen in one run).

At rest `calcPureAIFlow` keeps a running average of both 544x64 strips, 30% new, and compares the new ones with it
(`calcMotion`, as in the optical flow stitch). Where nothing moved, the flow is 98% of the previous frame's and 2% of the new one;
where something did, it is the new one. On the first such frame there is no average yet and the new flow is taken. Parts of the new
flow outside -60 to 4 strip pixels across the seam (-4 to 60 for the flow right to left), or 2 along it, are always left out.

## Speed

Exports at 5760x2880 on the computer this was made on (8 cores, Intel GPU, other jobs running): 239 ms per frame for an X4 clip and 577 ms
for an X5, where optical flow took 329 and 522 in the same session. The stitch alone takes 135 and 169 ms per frame, optical flow 218
and 181; the network itself 18 to 30 ms. Opening the network takes about 10 seconds, once per export or preview.

## Checked

Whole frames at 1024x512, 14 in a row each, without a differing pixel: X4, X4 Air, X5 and X6 from the start, without and with fusion;
an X4 from frame 60 and an X5 from frame 300; X6 and X4 Air without FlowState. Encoder input, 12 frames each: X6 in 8 and 10 bits,
X5 with fusion.

Behind glass, 14 whole frames in a row each with FlowState, also without a differing pixel: X4 types 9 to 13, X5 and X6 9 to 11, X4 Air 9, 10, 11 and 21;
without FlowState X4 type 11 and X6 type 10; with fusion X4 type 11 and X4 Air type 9. For X4 type 11 the network's input, the limits and the flows were
compared too, three frames. Encoder input, 14 frames each: X4 type 11, X6 type 10, X5 type 9 with fusion.

At 5760x2880, encoder input, 6 frames in a row (`tests/test_full_size.py`), also without a difference: X4 without and with lens guard A,
X5 and X6 (10 bit). Not compared at that size: the X4 Air, and the stitch with fusion.

Photos (X4, `tests/test_photo.py`), without a differing pixel: 003, 005, 012 and 050 at 1024x512; 005 without FlowState, with lens guard A and with fusion;
012 with both; 018 with both at 5888x2944, where the JPEG file is the same byte for byte. Photos of other cameras were not compared, there are none here.

Not compared: the X5 dive case on a clip whose `offset_state` is not 10 or 11 (lens types 117 and 118, no such clip), X5, X6 and X4 Air type 12 and X5's ND filters. The last two
give the same lens types as type 11.

The SDK does allow `-enable_stitchfusion` with this stitch.

`setAIFlowImpl1`, `classifyOnAiStitch` and the branches for other model versions do not run with this model and were not rebuilt.
