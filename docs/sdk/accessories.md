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

With type -1 `RenderModelCreator::DetectedAccessoryType` (0x4fdcfb0) chooses. Ours: `guess`. *Run* means seen in the running SDK, on our clips and on copies whose notes were
changed (`tools/sdk/accessory/renote.py`, captures with `tools/sdk/accessory/accauto.gdb`); *read* means only read in its code.

### Who decides

| | Rule | Where | |
|---|---|---|---|
| 1 | The lens type in the clip's own offset, 17 to 29, belongs to an accessory of an older camera: types 1, 7 or 8. None of our four cameras has such a lens, so ours leaves this out. | `GetEAccessoryTypeFromlensType` 0x4ffd2a0, `OffsetUtil::GetAccessoryType` 0x61902e0 | read |
| 2 | Sensor, on X5, X4 Air and X6 only: metadata field 104 (`guard_detected_type`). 1: guard A (11), 2: guard S (12), 5 to 8: nothing; 3, 4, none or anything else leave it open. | `GetMetaAccessoryTypeByHall` 0x4ffd240, table 0x4776B80 | run: X5 1, 2, 3, 4, 5, 8, X4 Air 1, 5, X6 2, 5; the rest read. X4 ignores it: run |
| 3 | Note: `offset_state`, field 68. 1 and 4: 11, 2: 8, 3: 10 (X4 Air 20), 5: 12, 6: 13, 7, 8, 9: 14, 15, 16 (X4 Air 21), 10: 10, 11: 9, else 0. | `GetMetaAccessoryType` 0x4ffe760 | run: X4 none and 0 to 11; behind a sensor's 5: X5 5, 6, 8, 10, 11, X4 Air 3, 5, 7, 10, X6 4, 7, 10; the rest read |
| 4 | A type the camera does not have becomes 0. X4 has 9 to 13, X5 9 to 12 and 14 to 16, X4 Air 11, 12 and 19 to 21, X6 9 to 12. | the same, with `Supported...Accessories` | run for X4 2, 7, 8, 9, X5 6, X6 7 |
| 5 | X4: the note stands, but for 13 (state 6) the pictures decide. | 0x4fdcfb0 | run, all states |
| 6 | X5, X4 Air, X6: a sensor's 1 or 2 wins over everything. | 0x4fdcfb0 | run, also against a note of 10 |
| 7 | The sensor leaves it open: the pictures decide, whatever the note says. | 0x4fdcfb0 | run: X5 with every state, X4 Air 0, 1, 3, 5, 7, 10, 11, X6 0, 3, 4, 10 |
| 8 | The sensor says nothing is on (5 to 8): the note stands, but if it is a dive case the pictures decide. | 0x4fdcfb0 | run |

So the note alone counts on X4 only. An X5 clip that notes a guard but has no sensor value gets what its pictures say, which can only be a dive case or nothing.

### The pictures

`AlgDetectedAccessoryType` (0x4fdc110) takes them from `GetFramesForAlgorithm` (0x5002030) to `RunAlgoForProtector` (0x4fda1a0). Trimming the export changes nothing: they are the clip's.

- Clip: the up to three pictures the camera stored in record 22 of the trailer, as for the [cooling shell](cooling-shell.md): NV12, both lenses side by side, 1664x832 on our clips. *Run.*
- Clip without them, or with another form of the record, as X6 has: frames of the video, at a tenth, half and nine tenths of its length in whole milliseconds: of each the key frame before it
  (`ExtractVideoSamples` 0x4ffef40, `FrameExporter::Seek` 0x5188600). They stay at full size and become BGR with FFmpeg's `fast_bilinear`, by BT.601 whatever the clip says. *Run* on X6 (10 bit), and on X4, X5 and
  X4 Air with the record hidden.
- Photo: the file as `cv::imread` gives it, at full size. That is libjpeg, not the stb_image that photos are stitched from. *Run.*

### X6

The classifier has no case for it, the answer is always nothing. *Run.* So a dive case on an X6 is never found, even if the clip notes one: rule 8 asks the pictures too.

### X5 and X4 Air

`compareOffsetWithStreamImgVoteImplOnInvisibleDiveColorPrior` (0x5aa6db0), every picture:

1. **Belt** of the right lens, seen through the lens type of a guard (115, 140): `getOriginBeltForCompareOffset` (0x5aa0960), `DirectMatcher::getImage` (0x5a566f0), `Dewarper::getLongitudeImage` (0x5989c20).
   The picture is made grey, then the rim of the lens from 84.5 to 90 degrees is unrolled to 1200x36, bilinear, cut to whole levels; black where the lens has no picture. *Run.*
2. Scaled to 400x36 (`cv::resize`, linear); rows 2 to 33 are described by `cv::HOGDescriptor`: window 400x32, blocks of 16x16, steps and cells of 8x8, 9 directions, clip 0.2, with gamma: 5292 numbers
   (`classify_on_belt` 0x59cf9a0, `ComputeHOGs` 0x59cf740). *Run.*
3. Linear classifier `models/cameraaccessory/2780de8f.xml`, or `761dd84e.xml` where the clip's field 96 (`bTorchmode`) is set. Above 0: a dive case. *Run*;
   the second file by telling the function that the lamp was on, as `MediaSDKTest` refuses a clip with that field set (error 11).
4. Only for pictures with a case: **under water?** `DetectUnderWater` (0x59d4920, 0x59d21b0). Each lens is scaled to 50x50; inside 0.7 of its circle red/blue and green/blue are averaged over both lenses
   (`InitFisheyeMaskv` 0x59d5ab0, `CalcColorRate` 0x59d0cf0). Red against green below 0.85 is water. *Run.*
5. If so, the belts of both lenses through the lens in water (117, 147) and in air (118, 149) are compared by their **moves**, below; air has to be better and sure of it to take the vote back. *Run* with step 3 made to say yes.

More than half of the pictures must show a case (a tie is nothing). It is in water if any vote for water is left, else in air: types 10 and 9, on X4 Air 20 and 19. The end of `DetectedAccessoryType` turns the lens type into
these numbers (`LensTypeToCameraAccessoryType` 0x4fd6360). The function also works out the likeness of the belts, but nothing depends on it.

**X5 with `offset_state` 10 or 11** is a dive case already, only the water is looked for: `detect_under_water` (0x5aa9b10), the first picture only, colour as in 4 and then the moves between the lens types 119 and 120 (at most 18 pixels
to the right). *Run* in air; in water with the colour check made to say yes. No classifier, so no file of the SDK. **X4 Air with 10 or 11**: nothing. *Run.*

### X4 with `offset_state` 6

`compareOffsetWithStreamImgVote` (0x5aae5e0), two votes for every picture:

1. **Dive case** (`...OnInvisibleDive` 0x5aa8b90). The [cube face](cooling-shell.md) below the camera is made 100x100 through lens type 106; 16 rows of the right lens's (from 36) and under them 16 of the left's (from 48), grey, are described with a window of 96x32
   from column 2 and go to `79e7d25b.xml` (`SVMClassify::Classify` 0x59d0e50). Not above 0, or a mean below 2: no case. *Run.*
   Else the belts through the lens types 71, 106, 86 and 87 are compared: if 86 or 87 has the highest **likeness**, 0.1 above both others, it is a case; if not, the moves of 86 have to beat both 71 and 106, or those of 87 have to and be sure.
   *Run* with the classifier made to say yes; there the moves said no. A yes from here on is only read.
2. In water or not: of the pictures where likeness decided, any for 86, if the moves were ever sure; otherwise the colour as above, any picture. *Run* with pictures of the X5 in its case on an X4: 9, and 10 when tinted like water.
3. **Guard** (`compareOffset` 0x5aaaed0): likeness through 71, 106 and 107. If the bare lens is best: none. If the best two are less than 0.1 apart the moves decide between them, and once more between the winner and the bare lens
   if these are less than 0.1 apart. Any guard becomes type 13, guard AS. *Run.* With battery type 2 (field 45) these belts begin a quarter
   turn further, and the SDK stops with an OpenCV error; ours goes on as with other batteries. *Run.* It then works out `getStructureScore` (0x5a99ed0) for both lenses and does not use it. *Run.*

The dive case goes first; for both, most pictures win, and of equals the better mean likeness.

### Likeness and moves

- **Likeness** (`compareOffsetUsingSSIM` 0x5aa1d30, `getMSSIM` 0x5a97050): columns 100 to 1099 of both belts without 7 rows above and below (lens types 86 and 107, whose belts start at 80.7 degrees and have 62 rows: 19 and 21).
  Structural similarity as in OpenCV's example (blur 11x11, 1.5), averaged where neither is black within 9x9; 0.7 of that and 0.3 of the share of pixels above 20.
- **Moves** (`compareUsingDisparity` 0x5aa6370, `calcDisparityDynamicStitch` 0x5aa5f60): the [dynamic stitch](dynamic-stitch.md) on the two belts, stood on end, one frame: 60 rows of 3 blocks, 0.37 degrees per pixel, direction 0.97,
  rows of one stretch at most 4 pixels apart. It gives a move for each row and how much texture it had (`GetRowTexRichness` 0x599c960). Over the rows that both candidates have, |move 1| - |move 2| is weighted by the mean texture,
  twice where the first is negative and the second positive; the sum's sign chooses. It is sure if the winner has 15 rows or more. If one has no rows, the other must have more than 15, or there is no answer.
  The guard's comparison also gives the first its way when more than 3 rows have signs like that and the second above 5 pixels.

### How sure it is

Scores of the classifier, above 0 is a dive case:

| Clip | Scores |
|---|---|
| X5, in a dive case (its notes: state 10) | 0.81, 1.08, 0.93 |
| X5, bare | -1.10, -1.04, -1.07 |
| X4 Air, bare | -1.02, -0.98, -1.11 and -0.66, -0.48, -0.66 |
| the same X5 clips and X4 Air with the lamp's model | 0.34, 0.61, 0.49; -1.30, -1.50, -1.65; -1.56, -1.37, -1.37 |
| X4 behind guard A, taken as state 6 | -1.05, -0.97, -0.94; a photo -0.63 |

Black pictures count as a dive case on X5 and X4 Air, in the SDK and in ours: a belt without anything scores 0.17. A clip whose stored pictures are black, the lens covered at the start, gets type 9 or 19.

A wrong yes needs two of three pictures on the wrong side. That is far off here, but these are four clips. State 6 only separates bare from guarded: our X4 clip and a photo with guard A get 13, as from the SDK.

### Ours

`--accessory auto`, the default, uses all of this; `guess.found` is the only place that decides, for the command line, projects, object finding and the web page. The classifier's files are read from the SDK's folder (`--sdk` or
`INSTANT_SDK`). Without it, or if the classifier's file is missing or damaged, the notes, the sensor, X5's state 10 and 11 and the guard's comparison of X4's state 6 still decide, as in the SDK without its file; a dive case is then not looked for, and a line says so. `--plain` does not look, as the SDK does without the option.
What it adds: nothing on X6 and where note or sensor decide; for one 1024x512 picture 0.1 s on X5 and 0.1 to 0.25 s on X4 Air; about 1 s on X4 with state 6, and some 4 s more on a clip without the camera's own pictures. Once per clip: it is
kept for as long as the program runs.

**Compared with the running SDK** (`tests/test_guess.py`): the same choice in all 77 captures: our clips and a photo, copies of them with other notes and sensor values, and runs whose checks were made to say yes; also for five more X4 clips and three photos,
each noting guard A. End to end six frames in a row at 1024x512 with `-1`, 0 differing pixels: X5 (gets 9), X4 (11), X4 as state 6 (13), X4 Air (nothing). In detail: the pictures, belts, strips and colour ratios are equal;
moves and texture equal for every pair of belts; likeness to 6e-8 and the descriptors to 9e-8, by which the SDK's own runs differ from each other too. An [independent check](accessory-detection-check.md) read the SDK without these notes, came to the same rules and compared more than 150 further runs; the SDK's answers on 108 of its changed copies are a test too
(`tools/sdk/accessory/accchoices.txt`, `test_copies`). Its only copies with another answer have a lens type of an older camera, rule 1, which ours leaves out, or belong to runs that the SDK refuses or that end in its error. Not checked, for want of a clip: a real dive case on X4, X4 Air and X6, any clip in water, and a clip
that notes guard AS.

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
