# Cooling shell (`-enable_coolingshell`)

Part of [what the SDK does](README.md); step 6a of the overview. Ours: `coolingshell`, with the tables in `mask` and `optflow`. **Exact.**

A cooling shell is a case around the camera; its rim hides the edge of the picture. If there is one, the SDK trusts the edge of
the lenses less. The picture changes only near the seam.

## When it acts

Only for X4 and X5: the detector handles no other camera, and the mask functions of X4 Air and X6 do not read the flag.

The camera has a setting of its own, field 105 of the metadata, and the option matters only where that leaves it open:

| Field 105 | Without the option | With it |
|---|---|---|
| 1, AUTO, or absent | no shell | look for one |
| 2, ON | shell | shell |
| 3, OFF | no shell | no shell |

Of our clips the SDK finds a shell in the X4 one, and says no to both X5 clips. X4 Air is never classified, X6 is "UNKNOWN", which counts as no.

## The detector: `CoolingShellStateDetection` (0x5002510)

No neural network: histograms of gradients and a linear support vector machine, from OpenCV. The models are plain XML files in the SDK,
`models/coolingshell`; instant reads them from the user's SDK (`INSTANT_SDK`, by default `.sdk/sdk`).

1. **Pictures.** `GetFramesForAlgorithm` (0x5002030) takes the three small ones the camera stored in the file, record 22 of the trailer:
   a 36 byte header, then for each picture 28 bytes and NV12 of 1664x832, both lenses side by side.
   To BGR with libyuv's BT.709 (0x5274110).
   A photo is looked at itself, at its full size.
2. **Lens.** The camera's offset is converted to that of a lens with a shell (`OffsetConvert::convertOffset` 0x5912f70): X4 to lens
   type 106, X5 to 115, with a focal length and polynomial of their own.
3. **Band.** A 200x200 cube face around the edge of the right lens (`CalcCube2FisheyeMap` 0x59d1430, `Dewarp::getCubeMap` 0x663b600: all in single
   precision), of which 40 rows are made (`cv::remap`, bilinear) and turned grey.
4. **Description.** `ComputeHOGs` (0x59cf740) on the 80x8 pixels at column 54, row 32 of the band: blocks 8x8, step 4, cells 4x4, 9 directions without sign, square root of the grey
   values, L2-Hys 0.2. 684 numbers.
5. **Answer.** `SVMClassify::Classify` (0x59d0e50): `w · x - rho`, against a limit; at least two of the three pictures decide.
6. **Rounds.** Up to three, with other rows of the face; the first that says shell ends it (`detectHeat` 0x5aa4570).

   | Camera | Models | Last row of the band | Limits |
   |---|---|---|---|
   | X4 | `0810e5c7`, then `bc29340e` (both lenses 7680 wide: `e6e1de02`, `7105bb47`) | 110, 112, 110 | 0, 0.1, 0.4 |
   | X5 | `heatX5_d1790022` | 105, 109, 111 | 0, 0, 0.4 |

## What a shell changes

- **Template stitch**: the fisheye mask's table of the largest angle by direction (`calcFisheyeMask...` 0x5b0b960 for X4, 0x5b115c0 for X5) is
  replaced for the right lens: `mask.SHELL`.
  Behind a [lens guard](accessories.md) the same, on X5 with a table of its own (0x5b12d3b); behind a dive case nothing changes here.
- **Optical flow stitch**: likewise the table of the edge (`calcPhiRadiusTableV6` 0x5a23cc0): `optflow.SHELL`, the same for both cameras. The dynamic stitch uses the same table.
  The dive case in water of X5 keeps its own.
