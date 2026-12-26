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

- [ ] **New defaults** (user, 2026-12-26): image fusion, denoise, defringe and deflicker on, in the command line and the web UI. What it takes:
  - Each gets a way to turn it off, and one option such as `--plain` turns all off, `--accessory auto` too. The comparisons with the SDK use it.
  - Defringe: our own version is the default. It left less violet than the SDK's, hardly touched real colours and needs no SDK (measured on two clips). `--sdk-defringe` stays.
  - Deflicker: the SDK's version, which only acts where the camera noted flicker. Ours is tested on simulated light only, so it stays opt-in until there is a real clip. Without the SDK's folder the step is left out with a message, not an error.
  - Denoise needs the SDK only for photos from ISO 400 on; without the folder it is left out there, with a message.
  - Side effect, as in the SDK: denoise turns the video of a 10 bit clip into 10 bit H.265. Say so when it happens.
  - Measure the time of a full-size export with all of them on. The preview may need to leave out the slow ones.

- [ ] **Make `--accessory auto` the default**, in the command line and the web UI (user, 2026-12-26). What it takes:
  - Now `auto` stops with an error when the clip does not say what was on the lenses. As the default it must go on without an accessory instead.
  - `--accessory none` turns it off. The comparisons with the SDK's own default have to use it, or they compare two different things.
  - `insv` says which accessory it used, and when a clip leaves the question open.
  - `--stitch sdk-ai` refuses an accessory (next items). Until that is solved, an accessory found by `auto` is left out there, with a message; one that was asked for by name still stops with an error.

- [ ] **Merge `geometry`** (photos, flat views, direction lock, lens guards and dive cases, colour spaces). *Done when* the full test suite passes and the branch is in `main`.
- [ ] **First: AI stitch behind lens guards, dive cases and filters** (the user asked for it twice). `--stitch sdk-ai` with `--accessory` stops with an error. See "AI stitch and lens guards" below.
- [ ] **AI stitch for photos.** Refused for the same reason: a photo has both lenses in one picture and other flow settings, and how the SDK runs the network on it was not worked out.
- [ ] **Compare more at full size, 5760x2880.** Most comparisons were made at 1024x512. At full size these are still to do: dynamic stitch, image fusion, AI stitch, defringe and colour plus on video. Sizes can pick other code paths, such as a finer mesh.
- [ ] **Direction lock pointing exactly up or down** stops with an error, because the SDK nudges its "up" direction there and that step was not rebuilt. Rare, but a long export should not die of it.

### AI stitch and lens guards

It is a gap in `insv`, not a known limit of the SDK. The two features were rebuilt separately, and nobody checked how the SDK combines them, so `insv` refuses rather than give a picture that may be wrong.

What a guard or case changes on the way to the network:

- **The lens model:** glass bends the light, so the same direction lands elsewhere in the picture. This part is already done, for every stitch.
- **The usable strip at the seam:** behind glass, optical flow uses only the middle of the strip where both lenses see the same thing. The AI stitch looks at a wider strip, and its network also gets masks of what each lens sees. Which width and masks the SDK gives it behind glass is not known.
- **How far the picture may move:** the limits for the network's answer are worked out from those masks.

*To do:* run the SDK with both options, compare it with ours with the refusal lifted, and read the code where they differ. *Done when* consecutive frames are identical for each accessory type and the refusal is gone.

This matters for the user's own footage: the X4 had standard lens guards on. Until it is done:

- `--accessory auto` with optical flow or dynamic stitch takes the guards into account.
- `--stitch sdk-ai` without `--accessory` works on those clips and matches the SDK's default, which ignores the guards.

## 2. Connect our own replacements

They stand in for the SDK's four locked networks, so that those features work without the SDK. All are finished on their own branches, off by default, and need their options in the command line and the web UI.

- [ ] **`--enhance natural|vivid`** (`own-colour`), instead of colour plus. Both looks stay; `vivid` is being moved closer to the SDK's. *Then* look at the new comparison sheet together. Also correct `docs/own/enhance.md`: it says the user ruled out an open network. The user never did; it was the coordinator's own conclusion, passed on wrongly.
- [ ] **Pick the best method on quality alone** (user, 2026-12-26: "personal use only, use whatever is best"). Some open networks were rejected or not tried because of their licence. Being tested now:
  - colour: AdaInt on all clips and smoothed over time, LUTwithBGrid, SVDLUT, against our `natural` and `vivid`;
  - seam: S2M2 and Fast-FoundationStereo, against the present network of `parallax`.
  *Done when* there is a comparison sheet for each, and the user has seen the colours, as those are a matter of taste.
- [ ] **`--defringe`** (`own-defringe`), instead of the SDK's defringe. Its correction of each lens's colour shift needs a small hook before the stitch.
- [ ] **Own deflicker** (`own-deflicker`): works out the lamp's bands from the clip's exposure times. Needs a third input to the stitch. To be labelled "tested on simulated light only" until there is a real clip (section 8).
- [ ] **`--stitch parallax`** (`own-aiflow`), instead of the AI stitch, marked experimental: things nearer than about 9 cm are cut, and edges of near things can be jagged. Its network is trained partly on research-only data. That is fine for personal use, and has to be looked at again if `insv` is ever distributed.

## 3. Speed

An export at 5760x2880 with optical flow made about 2 frames per second. Measure on a quiet computer first, then change what holds it up.

- [ ] **Decode on the GPU.** 480 frames were identical to the CPU's, 2.4 to 3.5 times as fast, so it can be the default. It needs a fallback to the CPU: the X4 Air run failed once with "hardware busy".
- [ ] **Decode once.** Optical flow decodes the clip a second time to see the brightness at the seam.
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

- [ ] **Point out noted lens guards.** When a clip says a guard was on and `--accessory` is not given, `insv info` and the web UI should say so and suggest `auto`, without changing the picture.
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
