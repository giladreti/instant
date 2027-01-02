# TODO

What is left to do in `instant`, why, and when an item is done. Written 2026-12-26. Sections 1 to 6 are in working order; 7 to 9 have no fixed place.

Rules that hold for every item:

- **The SDK's look is the default.** What gives exactly the same pixels may become the default. Everything else is opt-in and leaves the exact output untouched. The user's exceptions, on by default: `--accessory auto`, image fusion, denoise and defringe. One option turns all of them off, so that an export equals the SDK's plain one again.
- **SDK features are compared with the SDK**, over consecutive frames, on every camera they apply to. Some mistakes only show from the fourth frame on.
- **How the SDK behaves goes into `docs/sdk/`**, one file per feature; our own methods go into `docs/own/`.
- **Everything works in the command line and in the web UI**, for photos too where it makes sense.
- The encrypted `.ins` models are only run inside the user's own copy of the SDK. Their key and weights are not extracted.
- Clips, frames, SDK files and models never go into git.

## 1. Finish the core

- [x] **`geometry` merged**: photos, flat views, direction lock, lens guards and dive cases, colour spaces.
- [x] **New defaults, our defringe, `enhance` and AI stitch behind standard lens guards merged.**
- [x] **Exports that could hang.** The report about `--sdk-defringe` was a false alarm: a time limit for a whole group of slow tests had ended them. Looking into it showed that an export did wait for ever if one of its processes died or froze; it now ends with an error (`watch.py`).
- [x] **AI stitch behind lens guards, dive cases and filters**: exact over 14 frames for the 15 pairs of camera and type our clips allow; what is left is listed there. See [AI stitch](docs/sdk/ai-stitch.md).
- [x] **AI stitch for photos**: exact. See [AI stitch](docs/sdk/ai-stitch.md).
- [x] **Compared at full size, 5760x2880** (`tests/test_full_size.py`, 6 frames each): dynamic stitch, image fusion, AI stitch without and with lens guard A, defringe, colour plus and denoise are exact on the cameras listed in their pages. It found and fixed a mistake in the denoiser: wrong vectors in the last rows of large pictures.
- [x] **Direction lock pointing exactly up or down.** The error could only come from a lens calibrated to look straight up or down, never from holding the camera that way. Both cases now follow the SDK exactly ([direction lock](docs/sdk/direction-lock.md)).
- [x] **Gyro data that stopped an export**: a camera exactly upside down in a short clip, a clip thrown or falling, and missing or almost no gyro data. All as in the SDK now, also where the data starts late, ends early or has a gap; where the SDK writes nothing, the clip is rendered unstabilised with a note ([FlowState](docs/sdk/flowstate.md)).

## 2. Connect our own replacements

They stand in for the SDK's four locked networks, so that those features work without the SDK. `enhance`, `defringe` and `deflicker` are connected; the last one is finished on its own branch and needs its option in the command line and the web UI.

- [x] **`--enhance natural|vivid`**, instead of colour plus, off by default. The user approved the new `vivid` on normal pictures.
- [x] **Open networks for colour**, judged on quality alone: AdaInt, LUTwithBGrid and SVDLUT were worse than `vivid`; AdaInt with our protection steps came close ([enhance](docs/own/enhance.md)). None is added.
- [x] **Open networks for the seam**, judged on quality alone: S2M2, Fast-FoundationStereo and the larger Lite Any Stereo networks were not better than the present one, or far too slow ([comparison](docs/own/aiflow.md)). None is added.
- [x] **`--defringe`**, on by default.
- [x] **Its correction of each lens's colour shift** is part of `--defringe` where a clip measures as needing it: one of 55 clips, an X5. None of the X4 clips and photos does, so an X4 is not even measured ([numbers](docs/own/defringe.md)).
- [x] **Own deflicker**, `--deflicker auto|50|60`, off by default and in place of the SDK's: works out the lamp's bands from the clip's exposure times ([deflicker](docs/own/deflicker.md)). Labelled "tested on simulated light only" until there is a real clip (section 8). Not in the web preview.
- [x] **The SDK's deflicker is no longer on by default** (the user, 2026-12-27): on the X6 clip, the only one that set it off, it turned a ceiling fan's blades into ten ghosts, while no lamp flicker shows without it. `instant` now says when the camera noted flicker and names both deflickers.
- [x] **`--stitch parallax`** (`own-aiflow`), instead of the AI stitch, marked experimental: things nearer than about 9 cm are cut, and edges of near things can be jagged. Its network is trained partly on research-only data. That is fine for personal use, and has to be looked at again if `instant` is ever distributed.

- [x] **`--stitch auto`:** optical flow that stops before it pulls both lenses past the end of their pictures ([how and why](docs/own/auto-stitch.md)). That is what draws the dark line through a hand, a face or whatever else is very near below the camera; the flow itself is right there. Gone on three X4 clips, no flicker over 36 frames, the phone and the post as before. Places where the flow itself is wrong are not recognised: none was among the scenes.
- [ ] **`--stitch auto` stays an option** (the user, 2026-12-27), who wants to test it more later. Not the default for any camera until they say so. Not tried yet: X4 without guards, X5 and X6 with guards, dive cases.
- [x] **Exports while the computer goes to sleep.** An export now keeps the computer from sleeping when nobody touches it (`watch.awake`). A closed lid still sends it to sleep, as a laptop at work in a bag gets hot; `instant` then says that the computer slept and that the file should be looked at or made again.

## 3. Speed

- [x] **The graphics chip hung while decoding.** Intel's video engine hangs when two programs decode large pictures at once: two X5 exports side by side gave 4 hangs and neither finished in 40 s. Now only one instant at a time decodes there and the others take the CPU at once (`render._alone`): no hangs, both finished, same pictures. Another program that plays large video at the same time may still set it off; the CPU then goes on, as before.
An export at 5760x2880 with optical flow made about 2 frames per second. Measure on a quiet computer first, then change what holds it up.

- [x] **Measured a full-size export with all defaults on** (X4, 5760x2880, busy computer): 0.52 s a frame after the start, 0.21 s with `--plain`. Fusion took about 0.18 s, denoise 0.16 s; our defringe did not show in the export's time. Starting takes about 6 to 10 s.
- [x] **Decode on the GPU**, by default. The pictures are the CPU's. ffmpeg drops a picture the GPU fails on and still reports success, so any complaint makes `instant` go on from that picture on the CPU; one decoding thread avoided the "HW busy" failures of the X4 Air clips. `INSTANT_DECODE=cpu` turns it off.
- [x] **Decode once.** The seam search and the stitch now get the same pictures.
- [x] **Measured step by step**, 8 and 10 bits, before and after what follows ([speed](docs/speed.md)); `tools/times.py` measures again.
- [x] **Denoise.** Its motion search takes less than a third of the processor time it took, with the same bits. It stays on the CPU.
- [x] **Seam search.** A sixth of the processor time, with the same bits; both directions run at once.
- [x] **Starting**: 3 to 4 s in place of 8 to 15 on a busy computer. The driver keeps the compiled OpenCL programs.
- [x] **GPU encoder, opt-in**: `--codec hevc_vaapi`. Worth it for 10 bits, where x265 holds the export up. The video differs from the SDK's, so never the default.
- [x] **The SDK's networks go on running for the web preview**, for five minutes. That saves about 1 s a preview with the AI stitch and hardly anything with the others; more (opening one took 7 s) when the SDK's library has left the memory.
- [x] **As fast as the SDK, or faster.** On a quiet computer, X4, 95 frames, 5760x2880: `--plain` 10.0 s against the SDK's 11.5; the defaults 12.3 s against 23.6 with the SDK's fusion and denoise (22.7 before). Everything now runs in our own process ([numbers](docs/speed.md)).
- [x] **`--fast`**: the graphics chip encodes. Long exports 28.9 in place of 40.0 s, and at least as near to the stitched picture. Off by default.
- [x] **A third round, for long exports** (238 frames, one after another): `--plain` 30.4 s against the SDK's 47.6, the defaults 38.4 against 76.1, `--fast` 24.9, a third of the SDK's time. Fewer pictures between the kernels, lens maps in C, and the chip's low power encoder for `--fast` ([numbers](docs/speed.md)).
- [x] **Looks, lamps, films and single pictures in our own process, too:** `--enhance vivid` takes 43.8 in place of 70.8 s for 250 frames, the editor's paused picture 0.9 in place of 3.3 s, `instant frames` 1.4 in place of 3.9 s. A photo still takes about 6 s, nearly all of it the SDK's own denoiser ([numbers](docs/speed.md)).

## 4. Tests that do not force one look

Exact comparisons protect the SDK's look. These protect everything else, so that colours can be improved later.

- [x] **Made-up clip with a known answer** (`tests/synthetic.py`, `tests/test_known_answer.py`): marks land in place and stay there while the camera shakes, lines cross the seam, a flat view looks where it is told, flash and beep coincide, the video is whole. A frame too late, a lens slightly out of place and late sound were tried on purpose, and each made tests fail.
- [x] **Rules for each step** (`tests/test_rules.py`): sliders, `enhance`, seam weights, denoise, fusion.
- [x] **Runs that must agree** (`tests/test_agree.py`): twice the same command, one worker or five, GPU or CPU decoding, one frame alone or within a longer run.
- [x] **Colour report**, no pass or fail ([how](docs/colour-report.md)): `tools/colours/colour_report.py` renders chosen moments with two sets of options or two versions of the code, and writes a page with flat views side by side, a line to drag, and numbers.
- [x] **Faster tests** (the user, 2026-12-28: each new feature takes too long). Done: `tools/run_tests.py` runs only what a change can touch (the user's choice); `--all` once before a batch goes into `main`. The comparisons share their decoded pictures (`tests/conftest.py`, up to 5 GB in `.oracle/decoded`). Since 1 January 2027 the SDK's networks stay open from one comparison to the next (`networks` in `tests/conftest.py`: stitches, photos, deflicker, filters), and what the SDK and its networks answered is kept under the hash of the input and of the SDK's files (`tests/kept_networks.py`, `.oracle/sdk_answers`, `.oracle/network_answers`, 250 MB). On a busy computer, before and after: filters 358 to 88 s, deflicker 303 to 48, photos 253 to 110, other stitches 326 to 212. All 58 groups, 1,615 tests, take 17 minutes when nothing else of ours runs (34 minutes of test time; 52 before). What is left longest drives a browser, makes whole exports or compares 59 stitches, which is their purpose.
- [x] **Click through the web page in a real browser.** Done with the new editor page; `tests/test_web.py` drives Chrome with a made-up clip. Not tried there: the options that need the MediaSDK, and `parallax`.

## 5. Editor features

From the older project `look360` (`~/projects/insta360`, read only). None are SDK algorithms, so all are opt-in. In this order, as later ones build on earlier ones:

- [x] **Project file with shots:** cuts, 0.5x to 20x speed with matching sound, fades, joining shots into one film. Readable and writable by scripts. Includes several pictures from one photo. `instant edit`, `check` and `render` ([projects](docs/projects.md)), and on the web page.
- [x] **Playing preview:** steer the view by dragging while it plays and record that as keyframes.
- [x] **Shape buttons** 16:9, 4:3, 1:1, 3:4 and 9:16 on the picture (the user, 2027-01-01, who wants the editor to stay simple: no transitions, titles or automatic films).
- [x] **Object tracking:** `instant find` and `instant track` ([how](docs/tracking.md)): finds people, animals, vehicles and boats, follows them or anything else, and writes keyframes. All of it is on the web page, too. The finder's network has an AGPL licence: no problem for personal use, but it matters if `instant` is ever distributed.
- [x] **Fog removal:** `--defog` measures the grey veil of a fogged or smeared lens and subtracts it ([how](docs/own/fog.md)).
- [x] **Clean-up for narrow views:** tried and left out, as it takes real detail and hardly any false texture ([why](docs/own/clean.md)).
- [x] **Looks:** `--look hdr` and `--look bw`; clarity is `--definition`, which does the same ([looks](docs/own/looks.md)). The strengths are the user's to judge. On the web page, too.
- [x] **Colours at once:** the page's shader does the sliders; changing only colours does not stitch again.
- [x] **Pictures along the timeline**, above the shot's bar.
- [x] **The panel follows the selection:** a keyframe clicked on the timeline is alone in it; the full list is folded.
- [x] **Before and after** with a line across the picture, in place of "Hold: without the look".
- [x] **One line of buttons** at 1366 pixels: four switches went into a menu.
- [ ] **A new look for the page** (the user, 2027-01-01: no boxy buttons, no lines that break in two): "Small world". Done: icons and softer buttons, the line at the top, the tools at the side, Render as a menu, the tint from the sky, the line under the picture with the dots for what is rarely changed, one timeline with the globe beside it, the panels, narrow windows, dialogs and contrast, more room while it plays.
  To do: small worlds on the folder page, new pictures for the README and the film's scene with the editor.
- [x] **Plainer words on the page:** View, full quality, left/right and up/down.
- [x] **Folder page:** larger cards, sorting by date or length, favourites.
- [x] **Render several clips:** the projects of all ticked clips, one after another.
- [x] **Boundaries round objects** in the picture: outline, box or off.
- [x] **Shadows taken for people.** `track.shadow` leaves out what is only sunlit, warm-coloured ground made darker ([tracking](docs/tracking.md)): 12 of 13 on the marked moments, no real person lost.
- [x] **Shadows that still passed**, black ones and those on stone: a network that knows pictures and words is asked about dark "people" ([tracking](docs/tracking.md)). 42 of 47 go instead of 26, no real person lost.
- [ ] **Shadows on asphalt, snow or a lawn:** no clip of ours has one taken for a person, so nothing is measured there. One hiker far off in clip 079 (frame 4090) is still missed.
- [x] **Clip library:** a folder page with thumbnails.
- [x] **Contact sheet:** `instant sheet` ([small tools](docs/small-tools.md)). On the web page, too.
- [x] **Shot suggestions:** `instant suggest` writes a project with shots where something moves. It finds movement, not what is interesting; beside a walking camera that is often only the nearest wall. On the web page, too.
- [x] **Standalone 360 player:** `instant player`, a page beside an exported 360 video. On the web page, too.
- [x] **Recording date fix:** `instant date`, the only command that writes to camera files; shows the change first and can undo it ([how](docs/date.md)). On the web page, too.

Left out on purpose: `look360`'s seam options (several-band blending, colour matching between lenses, steady seam).

- [x] **Music** under a film ([how](docs/own/music.md)): in project files, `instant video --music`, and the Sound tab with its strip. The level of the clip's own sound, quieter music while people talk, a limiter.
- [x] **Voices, wind, everything else:** a level for each in the clip's own sound ([how](docs/own/sound.md)). Chosen by numbers, and liked by the one person who has listened. In the editor they are heard while it plays.
- [x] **HDR, and black and white, stay buttons** with one strength slider (the user, 2026-12-28). Sliders and a preset were tried and dropped.
- [x] **A modern command line** (the user, 2026-12-28): grouped help in colour, Tab completion for fish, bash and zsh (`instant completion`; zsh untested), a progress bar, "did you mean". argparse kept, as projects and the page check their options with it.

## 6. Walkthrough film

- [x] A film in the style of `~/projects/insta360/clips/_walkthrough/` after the agreed [scene plan](docs/walkthrough-plan.md), with a scene on object detection. Order: a still of each scene for the user to look at, then a rough cut with music, then the final render.

## 7. SDK parts that are read but not rebuilt

Small or rare; each is described in its file in `docs/sdk/`.

- [x] **`--accessory auto` on all cameras**: notes, sensor and pictures, as the SDK decides ([accessories](docs/sdk/accessories.md)).
- [ ] **HDR photo brackets.** The SDK merges three or more photos before the stitch. Only read, as there is no sample ([photos](docs/sdk/photos.md)).
- [ ] **Clips with both lenses in one video track** are refused, as are clips without exposure records and with an off-centre window crop. We have none.
- [ ] **AI stitch on other model versions**: those branches do not run with this SDK's model ([AI stitch](docs/sdk/ai-stitch.md)).
- [ ] **Other GPUs.** The last bit of the rounding is matched to this computer's Intel GPU. Elsewhere pictures may differ by a level here and there.

## 8. Waiting for footage

Cannot be finished or checked without it; no hurry.

- [ ] **Flickering lamps:** about 10 seconds indoors, shutter 1/500 s or faster, for our own deflicker. The user films it when the camera is at hand.
- [ ] **HDR brackets:** one bracketed set of photos.
- [ ] **`--accessory auto` with a real one**: a dive case on X4, X4 Air or X6, any clip in water, guard AS on an X4. The rules are the SDK's; what its classifier says of such pictures is not tried.
- [ ] **Accessories without a comparison:** some X5 lens types (117, 118), ND filters on X5, guard S on X4 Air, X5 and X6.

## 8b. For a friend's computer

- [ ] **Easy to install and working on a computer we do not know** (the user, 2026-12-31: a friend with a normal Windows PC, processor and graphics chip unknown). From source, with three files to
  double-click ([guide](docs/install.md)); proved on a fresh Windows 10 in a virtual machine without a graphics chip. Open until the friend has run *Check this computer*: any graphics chip under Windows.
- [ ] Later, to think about with the user (2027-01-01): distribution, such as prebuilt wheels. Until then everybody builds from source, and nothing compiled on the user's computer is handed out.
- [ ] Windows: decode and encode in the graphics chip (D3D11VA, NVENC, AMF, Quick Sync are in the ffmpeg that comes along). First correct, then quick.

## 9. Housekeeping

- [x] **Renamed from `insv` to `instant`** (the user, 2026-12-27). Since 2026-12-30 only the new name works, as the user asked.
- [ ] Update `README.md` and the status table in `docs/sdk/README.md` after each merge.
- [x] Merged worktrees in `.work/` removed (2026-12-30).

## Answered

- **The X4 had standard lens guards on** (user, 2026-12-26), as its clips and photos say. The SDK ignores that unless told, and so did `instant`; the user then chose `--accessory auto` as the default (section 1).

## Last of all, when everything above is done

- [x] **The film, committed so that it can be updated later** (the user, 2026-12-29): the finished video once (`docs/media/walkthrough.mp4`, below 95 MB, never a draft), its script with all captions and times,
  and the whole program in `film/`: change a caption, swap a clip, redraw one scene. Clips and frames stay out.
- [x] **New README** (the user, 2026-12-28). About what the program can do, not about whether it matches the SDK: that stays in `docs/sdk/`, with one link. In this order:
  1. The walkthrough film at the top: a picture out of it that opens the video. It needs the finished film.
  2. What it does, in a few lines, with ordinary pictures, and how to start it.
  3. The features people come for: the web editor (folder with moving previews, timeline, steering while it plays, live colours, before/after line), finding and following objects with outlines and names,
     flat views and small world, looks and `enhance`, fog removal, denoise, defringe, deflicker, lens guards found by themselves, stitches, photos, project files, small tools.
  4. Rendering on the graphics chip: what runs there (stitching through OpenCL, decoding) and `--codec hevc_vaapi`, with measured times and on what they were measured.
  5. The command line: Tab, progress bar, examples. Then cameras, what has to be installed, what needs the SDK's folder, and links to the documents.
  Say plainly what is experimental or untested. Every command in it is run once before it is called done. Pictures and film show the user's own clips and other people's faces: fine here (the user),
  but to be looked at again before the project is ever put online. No pictures from the X5 and X6 test clips.
- [x] **The skill for agents** (the user, 2026-12-28): `.claude/skills/edit-clip`, adapted from look360, so that an agent can edit footage with `instant`. Tried by an agent that knew nothing else; what it stumbled over is in it now.
- [x] **A private GitHub project, and `main` pushed to it** (the user, 2026-12-28). After the film and the README; the picture work in our own process (branch `own-process`) comes later and does not hold it up (the user, 2026-12-29). Private, only `main`, no other branch. Before the push look through the whole history, not only the last
  version: no clips, frames of the X5 and X6 test clips, SDK files, captures, networks, or keys. Say what footage is in it (film, pictures) and its size; GitHub refuses files above 100 MB.

