# Lens guards, dive cases and filters (`-camera_accessory_type`)

A piece of glass in front of the lens changes how it maps. The SDK takes that into account by rewriting the clip's lens
offset string before anything else reads it; every later step then sees another lens type with other numbers.
Ours: `accessory`, `lens.fov`, tables in `mask`, `optflow` and `radial`.

## Which types do something

`ins::CameraAccessoryType` (header `ins_common.h`). `MediaSDKTest` uses 0 unless told otherwise, so what the clip says about an accessory is
**not** used by default. Types that are not in this table leave the camera's offset as it is; 1 to 8 are for older cameras.

| Type | Meaning | X4 | X4 Air (its two lenses) | X5 | X6 | `--accessory` |
|------|---------|----|--------|----|----|---|
| 9 | invisible dive case, in air | 87 | 149 / 150 | 118 | 199 | `dive-case-air` |
| 10 | the same, in water | 86 | 147 / 148 | 117 | 198 | `dive-case-water` |
| 11 | lens guard A | 107 | 140 / 141 | 115 | 197 | `lens-guard-a` |
| 12 | lens guard S | 106 | 140 / 141 | 115 | 197 | `lens-guard-s` |
| 13 | lens guard AS | 108 | – | – | – | `lens-guard-as` |
| 14, 15, 16 | ND filters | 115 | 115 | 115 | 115 | `nd-filter` (X5) |
| 19, 20 | X4 Air's dive case, air and water | – | as 9 and 10 | – | – | |
| 21 | X4 Air's ND filter | – | 196 | – | – | `nd-filter` (X4 Air) |

The numbers are lens types (`ins::Lens::LENSTYPE`); the bare lenses are 71 (X4), 131 and 142 (X4 Air), 113 (X5) and 193 (X6).
With an ND type on the wrong camera the SDK warns and still uses 115, X5's lens; `instant` refuses. When the clip's `offset_state`
(field 68) is 10 or 11 both dive case types become 120 and 119, not on X6. Our X5 clip has a 10, and its pictures are exact only with that rule.

## The new offset

`RenderModelCreator::ProtectionCaseOffset` (0x4fd6640) picks the lens type, `OffsetConvert::convertOffset` (0x5912f70) makes the string. Version 6 strings,
which all four cameras' clips have, change like this for each lens; centre, angles, translation, tangential terms and size stay:

1. Distance of the projection centre, focal length in mm and distortion of the new lens: from a table for types 106 to 108, 115, 140, 196 to 198
   (`Lens::getV6distort`, 0x592a780); for the others by least squares (`getV6DistortAndFocalFromLens`, 0x590fb80): the image height, a polynomial of
   the angle, is sampled every tenth of a degree to half the field of view and fitted with r, r^3, r^5, r^7 and r^9 of the unified sphere model.
2. Pixels per mm of the sensor: the clip's own lens on the same angles, weighted least squares through the origin
   (`getPhysical2PixelScale`, 0x58fc1d0). For 197 and 198 only the height at 90 degrees counts (0x58fbe00).
3. The new focal length is the product, for both axes; divided by 1.002 for types 106 to 108.

Types 193 and 199 have a polynomial of degree 6 here, while the masks use one of degree 4.
The older strings (version 3) are converted too, but nothing reads them when there is one of version 6, so they are not rebuilt.

## What else depends on the lens type

- Field of view for the masks (`setOffset`, table at 0x479F7E0). It is not the same table as the projection's (0x49704E0).
- [Fisheye masks](seam-weights.md): the edge tables per angle, and the angle where the mask ends: 2 degrees inside half the field of view, but 96 degrees for
  106, 107, 140, 141 and 196, and 94 for 198 and 199. Types 86 and 87 go through the code for X3 (0x5b14790), which leaves the picture's border in the mask.
- [Seam rotation](seam-weights.md): `needCalcRotationFromIMUToBody` (0x5af30f0) is a list of lens types. 108 and 197 are not in it, so there the seam
  does not follow the lenses' tilt.
- [Optical flow](optical-flow.md): edge tables for 117, 119, 147, 148 and 198, cut off where they reach half the field of view.
- The strip of the optical flow (`calcLineImageMask`, 0x5a275f0): columns are left out at either side so that a given angle stays: `(60 - int(1080 * (angle / 400))) / 2` columns
  (field 0x1b0c). The angle is 8 degrees for 86, 87, 118, 120, 149, 150 and 199, 10 for 106, 108, 147 and 148, 12 for 117, 119 and 198, 13 for 115, 140, 141, 156, 196 and 197,
  and 15 for 107. They are cleared in the left lens's mask only. The limit per angle then starts at that column too, and on the left lens it can fill cleared columns
  again; the two masks are combined afterwards, so a few of those pixels come back. The usable strip has them, and so does ours.
- With the [dynamic stitch](dynamic-stitch.md) the margins are cleared in the same way, but the field is then set to that stitch's 8 columns, so the limit per angle starts there. That stitch also looks at a narrower strip and uses other limits: see its page.
- With the [AI stitch](ai-stitch.md) each lens's mask loses columns at its own outer edge only, some types have other angles, and three have other limits: see its page.
- The same strip is not eroded 9x9 for 106, 107, 108, 115, 140, 141, 156 and 196.
- For the same eight types two bands of the seam, 0.236 to 0.319 and 0.685 to 0.768 of its length, get a full search every 5 frames instead of every 10
  (`SeamlessBlenderImpl::initDISFlow` 0x5a0a4c0, `FDSFlow::updateInverseSearchFlag` 0x69ea740; `fdsflow.BANDS`). It shows from the fourth frame on.

FlowState, the draw call and the colour matrix know nothing of accessories.

## `-1`: found by the SDK itself

With type -1 `RenderModelCreator::DetectedAccessoryType` (0x4fdcfb0) chooses. Read, not rebuilt: the last step is a classifier.

1. A lens type in the clip's offset that already belongs to an accessory gives 1, 7 or 8.
2. `GetMetaAccessoryType` (0x4ffe760): the clip's `offset_state` (field 68): 1 and 4 give type 11, 2: 8, 3: 10 (X4 Air 20), 5: 12, 6: 13 (X3, X4), 7, 8, 9: 14, 15, 16 (X4 Air 21),
   10: 10, 11: 9, anything else 0. A type the camera does not support becomes 0.
3. On X5, X4 Air and X6 a hall sensor's value in the metadata (`GetMetaAccessoryTypeByHall`, 0x4ffd240) of 1 or 2 means guard A or S and wins; 3 and 4 mean undecided.
4. Where that leaves it open (state 6 on X4, no hall value on the others) frames of the clip go through a HOG and SVM classifier
   (`AlgDetectedAccessoryType`, 0x4fdc110, with `models/cameraaccessory/*.xml`).

Our X4 clip and all 38 photos have a 4 there, which gives lens guard A; the X5 clip has 10, those of X4 Air and X6 have 0.

Without the option (type 0, the SDK's default) none of this is looked at. `--accessory auto` does the first two steps where they decide, on X4, and says so where the
SDK would go on to the hall sensor or the classifier.

Run with `-1`, the SDK chose guard A for our X4 clip (from the clip's note), the dive case in air for X5 (hall value 100, then the classifier), and nothing for X6 and X4 Air;
the pictures equal ours with these types.

## Compared

`tests/test_accessory.py`, 1024x512, 0 differing pixels:

- pictures with FlowState, frames 0 and 1, template and optical flow: X4 types 9 to 13, X5 9 to 11, X6 9 to 11, X4 Air 9, 10, 11 and 21 (four consecutive frames for X4 type 9 with optical flow);
- what the encoder gets, 14 frames in a row, optical flow: X4 types 9 to 13, X5 and X6 9 to 11, X4 Air 9, 10, 11 and 21; the dynamic stitch: X4 and X5 type 11, X6 type 9; X5 type 11 with
  denoise, five frames;
- X5 type 9 with optical flow and without FlowState;
- the dynamic stitch, three frames each: X4 types 10 and 11, X5, X6 and X4 Air types 9 and 11;
- the [AI stitch](ai-stitch.md), 14 frames in a row: all of the types in the first line (`tests/test_end_to_end.py`);
- [image fusion](image-fusion.md), three frames each: template X5 and X4 Air type 9, optical flow X4 type 11, dynamic stitch X5 type 11 and X6 type 9;
- photo 005 with lens guard A, template and optical flow, and dynamic stitch with fusion;
- with a [cooling shell](cooling-shell.md) as well, two frames each: X4 types 9 to 13 (template), 10, 11 and 12 (optical flow) and 11 (dynamic); X5 types 9, 10 and 11 with template and optical flow, on a copy whose metadata says the shell is on;
- 144 offset strings of version 6 from the SDK's own `convertOffset`.

Not compared, for want of a clip: the lens types an X5 gets when its `offset_state` is not 10 or 11 (117, 118), guard S and the ND filters on X5, X6 guard S and X4 Air guard S.
They use the same code with the tables above.
