# TODO

What is left to do in `insv`, why, and when an item is done. Written 2026-12-26. Sections 1 to 6 are in working order; 7 to 9 have no fixed place.

Rules that hold for every item:

- **The SDK's look is the default.** What gives exactly the same pixels may become the default. Everything else is opt-in and leaves the exact output untouched. The user's exceptions, on by default: `--accessory auto`, image fusion, denoise, defringe and deflicker. One option turns all of them off, so that an export equals the SDK's plain one again.
- **SDK features are compared with the SDK**, over consecutive frames, on every camera they apply to. Some mistakes only show from the fourth frame on.
- **How the SDK behaves goes into `docs/sdk/`**, one file per feature; our own methods go into `docs/own/`.
- **Everything works in the command line and in the web UI**, for photos too where it makes sense.
- The encrypted `.ins` models are only run inside the user's own copy of the SDK. Their key and weights are not extracted.
- Clips, frames, SDK files and models never go into git.

## 1. Finish the core

- [x] **`geometry` merged**: photos, flat views, direction lock, lens guards and dive cases, colour spaces.
- [x] **New defaults, our defringe, `enhance` and AI stitch behind standard lens guards merged.**
- [ ] **Exports with `--sdk-defringe` can hang** (seen three times out of three in one test, not in another run). Being looked into. The defaults do not use that option. *Now:* a fix is written on `filters` (6874bc9), still to be reviewed and merged.
- [x] **AI stitch behind lens guards, dive cases and filters**: exact over 14 frames for the 15 pairs of camera and type our clips allow; what is left is listed there. See [AI stitch](docs/sdk/ai-stitch.md).
- [ ] **AI stitch for photos.** Refused so far: a photo has both lenses in one picture and other flow settings, and how the SDK runs the network on it was not worked out.
- [ ] **Compare more at full size, 5760x2880.** Most comparisons were made at 1024x512. At full size these are still to do: dynamic stitch, image fusion, AI stitch, defringe and colour plus on video. Sizes can pick other code paths, such as a finer mesh.
- [ ] **Direction lock pointing exactly up or down** stops with an error, because the SDK nudges its "up" direction there and that step was not rebuilt. Rare, but a long export should not die of it.

## 2. Connect our own replacements

They stand in for the SDK's four locked networks, so that those features work without the SDK. `enhance` and `defringe` are connected; the other two are finished on their own branches and need their options in the command line and the web UI.

- [x] **`--enhance natural|vivid`**, instead of colour plus, off by default. The user approved the new `vivid` on normal pictures.
- [x] **Open networks for colour**, judged on quality alone: AdaInt, LUTwithBGrid and SVDLUT were worse than `vivid`; AdaInt with our protection steps came close ([enhance](docs/own/enhance.md)). None is added.
- [ ] **Open networks for the seam**, judged on quality alone: S2M2 and Fast-FoundationStereo against the present network of `parallax`. *Done when* there is a comparison sheet. *Now:* S2M2 and the larger Lite Any Stereo networks are out; the present network leads. Fast-FoundationStereo is open.
- [x] **`--defringe`**, on by default.
- [ ] **Its correction of each lens's colour shift** needs a small hook before the stitch, and is not connected. It mattered on one of six clips (an X5).
- [ ] **Own deflicker** (`own-deflicker`): works out the lamp's bands from the clip's exposure times. Needs a third input to the stitch. To be labelled "tested on simulated light only" until there is a real clip (section 8). *Now:* `--deflicker auto|50|60` is written on its branch, still to be reviewed and merged.
- [ ] **`--stitch parallax`** (`own-aiflow`), instead of the AI stitch, marked experimental: things nearer than about 9 cm are cut, and edges of near things can be jagged. Its network is trained partly on research-only data. That is fine for personal use, and has to be looked at again if `insv` is ever distributed. *Now:* connected on its branch, still to be reviewed and merged.

## 3. Speed

An export at 5760x2880 with optical flow made about 2 frames per second. Measure on a quiet computer first, then change what holds it up.

- [ ] **Measure a full-size export with all defaults on.** Denoise runs on every export now and is likely the slowest step.
- [x] **Decode on the GPU**, by default. The pictures are the CPU's. ffmpeg drops a picture the GPU fails on and still reports success, so any complaint makes `insv` go on from that picture on the CPU; one decoding thread avoided the "HW busy" failures of the X4 Air clips. `INSV_DECODE=cpu` turns it off.
- [x] **Decode once.** The seam search and the stitch now get the same pictures.
- [ ] **Denoise.** Its search works on full pictures on the CPU. Move it to OpenCL if that gains; default only if exact.
- [ ] **Optical flow and dynamic stitch matching:** move only if the measurement says they hold up the export.
- [ ] **GPU encoder, opt-in.** The video differs from the SDK's, so never the default.
- [ ] **Keep the SDK's networks running for the web preview.** Each preview picture now starts them afresh, which takes about 10 seconds.

## 4. Tests that do not force one look

Exact comparisons protect the SDK's look. These protect everything else, so that colours can be improved later.

- [ ] **Synthetic clip with a known answer** (`tests/synthetic.py`, not in git yet): a painted sphere filmed by two invented lenses. Marks must land in place, stay still with stabilisation, lines must cross the seam, flash and beep must coincide. First results: marks within 0.05° with a still camera, 0.13° with a shaking one.
- [ ] **Rules for each step**, on any clip: less motion with stabilisation; seam weights from 0 to 1 that add up to 1; sliders at 0 change nothing; more exposure is never darker; denoise lowers noise and keeps edges; exports have the right length, frame count, tags and sound sync.
- [ ] **Runs that must agree:** twice the same command, one worker or several, GPU or CPU decoding, one frame alone or within a longer run (template stitch).
- [ ] **Colour report**, no pass or fail: chosen frames before and after, side by side, with numbers.
- [ ] **Click through the web page in a real browser.** Its server is tested with real exports, but nobody has used the new controls yet.

## 5. Editor features

From the older project `look360` (`~/projects/insta360`, read only). None are SDK algorithms, so all are opt-in. In this order, as later ones build on earlier ones:

- [ ] **Project file with shots:** cuts, 0.5x to 20x speed with matching sound, fades, joining shots into one film. Readable and writable by scripts. Includes several pictures from one photo.
- [ ] **Playing preview:** steer the view by dragging while it plays and record that as keyframes.
- [ ] **Object tracking:** find and follow people, animals and vehicles, or a chosen shape, and aim the view at them. The older project's people finder has an AGPL licence: no problem for personal use, but it matters if `insv` is ever distributed.
- [ ] **Fog removal:** measure the grey veil of a fogged or smeared lens and subtract it.
- [ ] **Clean-up for narrow views:** remove compression grain when a small part of the picture is enlarged.
- [ ] **Looks:** ready-made HDR and black and white, clarity.
- [ ] **Clip library:** a folder page with thumbnails.
- [ ] **Small tools:** contact sheet; shot suggestions; recording date fix (the only one that writes to camera files: shows the change first and can undo it); standalone 360 player.

Left out on purpose: `look360`'s seam options (several-band blending, colour matching between lenses, steady seam).

Maybe later: **music**. The raw sound is already a stage of its own between decoding and encoding, so it has a place to go.

## 6. Walkthrough film

- [ ] A film in the style of `~/projects/insta360/clips/_walkthrough/`: one frame's way through the pipeline, showing every feature, why and when it is used and how it works, with real maps, flow and masks. Last, so that it can show everything. Uses the user's own clips where possible; scenes with the X5 and X6 test clips are marked, as those may not be published.

## 7. SDK parts that are read but not rebuilt

Small or rare; each is described in its file in `docs/sdk/`.

- [ ] **`--accessory auto` beyond X4.** The SDK goes on to a sensor value and a picture classifier on X5, X6 and X4 Air ([accessories](docs/sdk/accessories.md)).
- [ ] **HDR photo brackets.** The SDK merges three or more photos before the stitch. Only read, as there is no sample ([photos](docs/sdk/photos.md)).
- [ ] **Clips with both lenses in one video track** are refused, as are clips without exposure records and with an off-centre window crop. We have none.
- [ ] **AI stitch on other model versions**: those branches do not run with this SDK's model ([AI stitch](docs/sdk/ai-stitch.md)).
- [ ] **Other GPUs.** The last bit of the rounding is matched to this computer's Intel GPU. Elsewhere pictures may differ by a level here and there.

## 8. Waiting for footage

Cannot be finished or checked without it; no hurry.

- [ ] **Flickering lamps:** about 10 seconds indoors, shutter 1/500 s or faster, for our own deflicker. The user films it when the camera is at hand.
- [ ] **HDR brackets:** one bracketed set of photos.
- [ ] **Accessories without a comparison:** some X5 lens types (117, 118), ND filters on X5, guard S on X4 Air, X5 and X6.

## 9. Housekeeping

- [ ] Update `README.md` and the status table in `docs/sdk/README.md` after each merge.
- [ ] Remove merged worktrees in `.work/` and temporary files. The disk is about 95% full.

## Answered

- **The X4 had standard lens guards on** (user, 2026-12-26), as its clips and photos say. The SDK ignores that unless told, and so did `insv`; the user then chose `--accessory auto` as the default (section 1).
