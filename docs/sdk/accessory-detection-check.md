# What the SDK does with `-camera_accessory_type -1`: an independent check

MediaSDK 3.2.0, `libMediaSDK.so`. Written from the library and from runs of `MediaSDKTest` only, **before** reading `docs/sdk/accessories.md`, `src/instant/accessory.py` or the branch `accessory-auto`. (Limit of that blindness: in process lists and in `.oracle/` I saw the names and arguments of the other agent's capture jobs, such as `x5_h1=x5|68=0 104=1|`; not its code, text or results.)

Tools: `tools/oracle/accwhy.gdb` prints every source and step with the SDK's own return values; `tools/oracle/accmeta.py` shows and changes the metadata of copies; `tools/oracle/accframes.py` changes the stored classifier pictures of copies.
**R** = seen in a run, **L** = only read in the library.

## Where the choice is made

`MediaSDKTest` hands the option on unchanged (default 0, so without the option nothing is detected). `CreateRenderModel` (0x4fde280) calls `DetectedAccessoryType` (0x4fdcfb0) if the value is -1 and writes the answer over the -1. It is called once per render model: image sequence (0x4fb0b20), photo (0x4fc0b70), video export (0x4ff3280). No other caller. RealTimeStitcher has its own setter and was not looked at.

## The decision

| step | source | for | rule | |
|---|---|---|---|---|
| 1 | hall sensor, metadata 104 `guard_detected_type` (0x4ffd240, table 0x4776B80) | X5, X4 Air, X6. Elsewhere not read | 1 → 11, 2 → 12, 3 and 4 → "undecided", 5..8 → 0 (an ND filter is on), missing, 0 or ≥ 9 → "undecided" | R (1, 2, 3, 4, 5, 6, 8, 9, missing; 7 L) |
| 2 | lens type in `offset`, metadata 5 (0x4ffd2a0, table 0x48564C0) | every camera | 17, 27 → 1; 29 → 7; 24 → 8. If it hits, steps 3 and 4 are skipped. Old cameras only write these | R (all four) |
| 3 | note `offset_states`, metadata 68 (0x4ffe760) | X3, X4, X5, X4 Air, X6 | table below; a type the camera does not support becomes 0 (0x4ffe3c0, 0x4ffe0c0) | R |
| 4a | the note is the answer | X4 (X3 the same, L) | except note 6 "auto" = 13: the classifier decides | R |
| 4b | hall undecided: **the classifier decides, the note is not used** | X5, X4 Air, X6 | | R |
| 4c | hall 5..8 or 1, 2: the note is the answer | X5, X4 Air, X6 | except a dive case (9, 10, 19, 20): the classifier decides | R |
| 4d | other cameras | | always the classifier | L |
| 5 | hall 1 or 2, again | X5, X4 Air, X6 | 11 or 12 wins over everything, step 2 included | R |

On X5, X4 Air and X6 the classifier is started even where its answer is thrown away (0x4fde025), and twice where hall is undecided. Same pictures, same numbers; only time.

### The note

| note | X4 | X5 | X4 Air | X6 |
|---|---|---|---|---|
| 0, none, 12 ND128, 13 joystick | 0 | 0 | 0 | 0 |
| 1 sphere protect, 4 protect A | 11 | 11 | 11 | 11 |
| 2 diving water (old: 8) | 0 | 0 | 0 | 0 |
| 3 diving water 2/3 | 10 | 10 * | 20 * | 10 * |
| 5 protect S | 12 | 12 | 12 | 12 |
| 6 protect auto | 13 → classifier | 0 | 0 | 0 |
| 7, 8, 9 ND16/32/64 | 0 | 14, 15, 16 | 21 | 0 |
| 10 diving water pro | 10 | 10 * | 0 | 10 * |
| 11 diving air pro | 9 | 9 * | 0 | 9 * |

\* replaced by the classifier's answer. For X5, X4 Air and X6 the whole table counts only with hall 1, 2, 5..8, and with 1, 2 the hall wins anyway.

Run on changed copies of our X5, X4, X4 Air and X6 clips: X5 notes 1 to 13 and none with hall 5, 6 or 8; X4 notes 0, 1, 2, 3, 5, 6, 7, 10, 11, 12, none (4 is the real value); X4 Air 3, 4, 7, 8, 9, 10, 11; X6 3, 4, 5, 7, 10, 11. The other cells are L.

## The classifier (0x4fdc110, 0x4fda1a0)

**Pictures** (0x5002030, 0x5000850).
- Photo: the first input through `cv::imread`, one picture of both lenses (R: 1 picture, 5888x2944).
- Video: the three NV12 pictures the camera stored in **trailer record 22**, "shell recognition data" (0x50242f0). Header 36 bytes: u32 1, u32 size, i64 1, u32 count (1..3); per picture 28 bytes of header and the NV12 data. X4, X5, X4 Air: 1664x832. R.
- If the record is missing or its header does not fit (R: version 2, count 0, count 4): decoded pictures at int(10 %, 50 %, 90 % of the duration in ms) (0x4ffef40), sought **without exactness: the key frame before that time**. R on X5: 286, 1434, 2582 ms gave the pictures of 0, 0 and 2.002 s (mean difference to ffmpeg's 1 level; other times 5 to 12). The two tracks are put side by side, on X5 the second track left.
- X6 has a record of 2048x1024, but its third number is not 1, so it is refused and the clip decoded. R. It does not matter, see below.
- It is always the whole asset, never the exported part: `MediaSDKTest` has no trim, and frame index 0 or 0-40-80 gives the same. Fewer than three pictures are allowed (R: 1 and 2). No picture → 0 (L).

**Models** `cameraaccessory/`: `d1f3e452`, `0db3a7a0` and a third: `79e7d25b` (X4), `2780de8f` (X5, X4 Air), `761dd84e` (X5, X4 Air in torch mode). Only the third is loaded for these cameras, none for X6. R except torch. **A video in torch mode (metadata 96 = 1) is refused by the SDK**, "The input material does not meet the requirements", image sequence (0x4fb0b20) and video export (0x4ff3ac0) alike: R. So the torch model can only matter for photos (L). Battery type 2 changes nothing on X5 (R).

**Notes 10 and 11** (raw note, before the table): `detect_under_water` (0x5aa9b10) on the **first** picture only. On X5 it only answers water → 10 or air → 9 (never "none", R with pictures without a case: 10). X4 Air, X6: 0 (R).

**Other notes, X5 and X4 Air** (0x5aae5e0, 0x5aa6db0), per picture:
1. The belt around the join for the offset with standard guards, grey, resized to 400x36; HOG of its 400x32 centre, block 16, stride 8, cell 8, 9 bins, gamma on: 5292 numbers. SVM > 0 → dive case.
2. If so, colour: mean(R/B) / mean(G/B) on the picture's halves. < 0.85 → water, else air.
3. Most pictures win; a tie means **no case** (R: dive, none → 0, both orders). If a dive case wins, **one** water picture is enough for water (R: 1 of 3, first or last).
4. Water → X5 10, X4 Air 20. Air → X5 9, X4 Air 19.
Never guards or ND filters.

**X4 (note 6 only)** (0x5aa8b90, 0x5aae1e0): first the dive case per picture (SVM on the picture below, then SSIM > 0.1 or the disparity between the lenses), water or air as above → 10 or 9. Else the belts of both lenses are compared for the offsets none / A / S / auto (0.7 MSSIM + 0.3 ratio, near ties below 0.1 by disparity) → 0, 11, 12, 13. R: 0, 9, 10, 13. 11 and 12 are L.

**X6**: no case in the code for it, the recommended offset is empty → always 0. R.

**Missing model file**: no error. X5: "no dive case", 0, but with note 10/11 still 9 or 10 (no SVM there). X4: the comparison still runs. R.

### Numbers

| clip | note, hall | SVM | colour | result |
|---|---|---|---|---|
| x4 | 4, - | not run | | 11 |
| x4, note 6 | 6, - | | 1.119, 1.107, 1.031 | 13 |
| air | 0, 3 | -1.017 -0.979 -1.109 | | 0 |
| air2 | 0, 3 | -0.665 -0.485 -0.659 | | 0 |
| x5 | 10, - | not used | 1.500 | 9 |
| x5, note 0 | 0, - | 0.814 1.079 0.935 | 1.500 1.443 1.435 | 9 |
| the same, decoded | 0, - | 1.094 1.094 0.988 | 1.289 1.289 1.307 | 9 |
| x5b | 0, 3 | -1.103 -1.037 -1.071 | | 0 |
| x6 | 0, 3 | not run | | 0 |

Pictures exchanged on the x5 copy (d = x5's own, n = from x5b, w = tinted blue-green): nnd 0, ddn 9, dn 0, nd 0, d 9, wdd 10, ddw 10, nnw 0, www 10; note 10: wdd 10, nnn 10; note 11: dww 9.
No X4 Air clip with a dive case here, so 19 and 20 were reached with a copy of the model whose constant was changed to always say "dive": colour and type number are R, a real yes on X4 Air is not.

## Photos

The same function and table (X4: notes 0, 3, 4, 5, 6 → 0, 10, 11, 12, 13, R). Two unchanged photos of the user: note 4 → 11. For X5 there is no photo; an X4 photo with the camera name changed ran the X5 path with one picture (R for the path; its numbers mean nothing: the belt was empty, and an empty belt gives +0.172, a "dive case").

## Can it change

Within an export no: with the SDK let run to the end it chose once (video export of all 86 frames, image sequence 0-40-80, photo). Between runs no: the same numbers each time, also decoded.

## Who else reads the metadata

`ProtectionCaseOffset` (0x4fd6640), which turns the type into lens data, reads the raw note again: with type 9 or 10 **and note 10 or 11** it takes the "pro" conversions 57 and 56 on every camera but X6; with any other note X4 takes 48, 47 and X5 55, 54. So 9 with note 10 is not the same picture as 9 with note 0. X6 comes first with its own 77, 76. This holds for an explicit type too. L, except that the re-reading is seen in the log of every export that ran on. `CoolingShellStateDetection` (0x5002510) uses the same pictures for the cooling shell, not for the accessory.

ND filters (14 to 16 on X5, 21 on X4 Air) come only from the note with hall 5..8.

# Phase 2: against `docs/sdk/accessories.md` and the branch `accessory-auto`

Everything above was committed (a0e7bc2) before the other document and code were opened. Compared: commits 0d4072d and 58fd775 of `accessory-auto` (`guess.py` is the same in both).

## What I had wrong or open

- X4, note 6: I took from the code, marked L, that the comparison can end as 11, 12 or 13. It cannot: **any guard becomes 13** (`compareOffset` sets 3 at its end). The other document is right. 0 and 13 were run many times, behind guard A too.
- Battery type 2 on X4 with note 6: not run in phase 1. The SDK **stops with an OpenCV error** ("matrix.cpp:808"), as the other document says. Ours answers 13.

No other disagreement about the decision. One gap: the lens types 17, 24, 27, 29 are left out there on purpose. In the SDK they win over the note (copies: 1, 8, 1, 7; ours 11 from the note). No clip of these four cameras has such a type, so nothing to do.

## Choice of the SDK and of ours on the same files

`guess.found` on the same copies in the same state as the SDK got them:

| files | same | not the same |
|---|---|---|
| 91 copies: notes, hall, lens types, torch, record missing or changed, pictures exchanged | 82 | 5 with an old lens type (above); 4 in torch mode, which the SDK refuses |
| 11 more: hall 6, 7, 8; X4 Air notes 10 and 11; the X5 clip in its case with its camera named X6 | 11 | |
| 6 with a model that always says "dive case": X4 Air 20, 20, 20, 19, X4 13, 13 | 6 | |
| 44 more: random pictures of 13 clips, tinted, darkened, black, lenses exchanged | 43 | 1: battery 2, SDK stops |
| 6 clips and 2 photos unchanged; 6 copies of a photo | 14 | |

Reached with real pictures there, which the other document has as "read" only: X4 note 6 → dive case in air and in water (pictures of the X5 in its case), and X5 in water. Classifier scores agree to the three decimals I compared.
Frame 0 of the x5 clip, 512x256, optical flow, found by itself: 0 pixels differ from the SDK's with -1. Frame 40 from the middle: the same accessory is chosen; the picture differs as it does with `dive-case-air` named, so not because of the choice.
The X5's pictures of a real dive case give 0 as soon as the camera is called X6 (notes 0, 3, 10), and on X4 Air with notes 10 and 11: the claims "always nothing" hold.
`--plain` and `--accessory none` do not look, a named accessory is taken as it is.

**Black pictures are a dive case** for X5 and X4 Air, in the SDK and in ours: an empty belt scores +0.172. A clip whose stored pictures are black (lens covered at the start) gets type 9 or 19.

## Faults found

1. **A folder of the SDK without the classifier's file stops every command**: `instant: [Errno 2] No such file or directory: .../cameraaccessory/2780de8f.xml`, exit 1, `info` and `frames` alike, on an X5 clip without any accessory option. Only a missing *folder* is caught. The SDK goes on without an accessory.
2. X4 with note 6 and no SDK folder: ours says "not looked for a dive case" and uses nothing. The guard comparison needs no classifier; the SDK without the file still answers 13. Small: no clip here notes 6.
3. `instant info` says "name its folder with --sdk", but has no such option (`INSTANT_SDK` works).

## Would the tests notice a wrong decision?

One change at a time in a scratch copy, then `tests/test_guess.py` and `tests/test_defaults.py` without `test_whole`:

Noticed (23): votes, tie, water limit 0.6, water by one picture, water reversed, order of note and sensor, open sensor, a noted dive case taken as it is, sensor 1 and 2 exchanged, 3 and 5 changed,
notes 1 and 5, ND on X4, X4 reading the sensor, X5's notes 10/11 to the classifier, X4 Air's numbers, the moments of the decoded pictures, their order, no decoded pictures, X4's guard as 11, the torch model, `--plain` looking.

Not noticed (14), and whether the copies in `tools/oracle/accchoices.txt` would:

| change | the copies notice |
|---|---|
| X5: note 11 not treated like 10 | yes |
| X5 note 10/11: the last picture instead of the first | yes |
| X4 note 6: never a dive case; always water; never water | yes, all three |
| sensor 7 taken as open | should: hall 7, note 0 gives 0, not 9 (not tried) |
| note 9 → 15; X6 without type 12 | should: hall 5, 16 and 12 (not tried) |
| X4 Air note 3 → 10; note 10 to the classifier | no: same answer without a real case |
| X4: votes, near tie 0.1, margin 0.1 | no |
| water only looked for above 0.5 | no |

`accchoices.txt` has the SDK's answer for each copy that uses only our own clips; `accmeta.py` and `accframes.py` make the copies.

## Verdict

The decision is the SDK's. It goes in after fault 1 is mended. Faults 2 and 3 and the tests above are worth doing, but nothing decides wrongly without them.
