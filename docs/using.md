# Using instant

Everything in detail; the [README](../README.md) is the short way in. Commands here start with `uv run`, from the project's folder.

```bash
uv run instant info clip.insv
uv run instant video clip.insv out.mp4                          # 5760x2880, optical flow, FlowState
uv run instant video clip.insv out.mp4 --size 3840x1920 --codec libx265 --bitrate 60M
uv run instant video clip.insv out.mp4 --crf 20 --preset slow --sound copy      # our own encoder settings, the clip's own sound
uv run instant video clip.insv out.mp4 --music song.mp3 --music-level 60 --sound-level 30      # a song under it, the clip's own sound quieter
uv run instant frames clip.insv folder --start 100 --count 5     # folder/100.png ...
uv run instant photo picture.insp out.jpg                        # quality 100, as the SDK writes it
uv run instant video clip.insv flat.mp4 --view fisheye --yaw 90   # an ordinary 1920x1080 video
uv run instant photo picture.insp world.jpg --view small-world --size 2160x2160 --exposure 20
uv run instant web ~/Videos --out ~/Videos/exports               # http://127.0.0.1:8360/
```

`instant --help` lists the commands and `instant video --help` the options of one, in groups; `instant help video stitch` says all about one of them. In a terminal they are in colour, unless `NO_COLOR` is set.

**Tab** completes commands, options, their values, and the files that fit (`.insv`, `.insp`, project files, folders). For fish, once, then open a new shell:

```bash
uv run instant completion fish > ~/.config/fish/conf.d/instant.fish
```

That works for `uv run instant ...` and for `instant` alone. To have the latter everywhere: `ln -s "$PWD/.venv/bin/instant" ~/.local/bin/instant`. bash and zsh need it, and then a line in
`~/.bashrc` or, below `compinit`, in `~/.zshrc`: `source <(instant completion bash)`, or `zsh`.

## Several shots, cuts and speed

A project file describes shots of a clip: where the camera looks, what is cut out, what plays faster, fades. `render` makes a video of each, or one film:

```bash
uv run instant edit clip.insv -o plan.json                       # then change plan.json
uv run instant check plan.json                                   # what is wrong, or the shots and their lengths
uv run instant render plan.json --join film.mp4                  # --preview: small and quick
```

[Projects](projects.md) explains the file with a full example. Keyframes for `instant video --keys` can have a `"move"` too: `ease`, `linear`, `smooth` or `hold`.

## The web page

`instant web FOLDER` shows every clip and photo of a folder as a small world; move the mouse over one and it opens into its pictures, from the clip's beginning to its end; click it to edit. `instant web CLIP` opens the editor at once.
Only this computer can reach the page, and it loads nothing from the internet.

- **Folder page:** the small worlds are made once for each clip, in the background, with more contrast in fog and dusk so that you can tell clips apart. Three sizes, order by date or length, a filter, and a star for favourites. Stars are kept in `~/.config/instant/favourites.json`, never with your clips. File name and camera stand below each. Files that cannot be read are
  folded away at the end.
- **Render several clips:** tick them (the box appears when you point at one) and press "Render projects". All their saved projects are rendered, one after another; a failure does not stop the rest, and a list says what was made, what failed and what was
  left out. Clips without a project are left out. Nothing is replaced: if a project was rendered before, the page asks first, and new files lie beside the old ones.
- **Aim** by dragging the picture, zoom with the wheel. Paused, that sets a keyframe at the playhead. While the clip plays it steers: the way is recorded as keyframes until you let go.
- What plays is a **draft** from the camera's small copy (`.lrv`; without one, a copy is made when you open the clip). When the picture stands still, **full quality** replaces it after some seconds: the same
  stitch as a render, with your settings. The lower left corner of the picture says which one you see: a full dot is full quality. Renders never use the draft.
- **More room while it plays:** after two and a half seconds without mouse or keys the controls fade and the picture fills the window. Move the mouse, press a key or pause, and they are back where they were.
- **Colours show at once** while you move a slider; the exact picture follows when you let go. "Before | after" (key B) puts a line across the picture: the original on the left, colours and corrections on the right.
- **Lens fog** (Corrections) takes off the veil of a fogged lens. The page first measures the lenses, some seconds for every ten seconds of a clip, and keeps the result. The draft does not show it, full quality does.
- **Looks** (Color & effects): HDR, and black and white, with a strength, after enhance and before the colours ([looks](own/looks.md)). They need full quality; the draft plays without them, and says so.
- **Contact sheet:** the button with a grid on a card, or under i, shows the whole clip in one picture.
- **Suggest shots: movement** (Timeline, the wand) writes a new project with shots where something moves, and opens it. It finds movement, not what is interesting. A project that is there is never written over.
- **Play as a sphere:** the link beside a finished render of the whole sphere. Drag to look around, wheel to zoom out to a small world.
- **The timeline** is one picture: on top the seconds, under them the way of the camera as a line through its keyframes, then the film. In the line the middle is the front, up is right, down is left, top and bottom are behind, and each dot is a keyframe; where the camera passes straight behind, the line leaves at one edge and comes in at the other. Each shot is a block of pictures of what its camera sees, a stretch that is cut out of it is small,
  and a tinted stretch of the line plays faster or slower. Drag a dot to move a keyframe, the ends of a shot or of a cut to trim. "Shot" and "Clip" above it choose how much it shows. The finished film, without the cuts, lies below with its music.
- **The globe** beside it is the whole sphere from outside, with a frame round what the camera sees. Drag it to turn the camera, as in the picture.
- Click a keyframe on the timeline and the panel shows that one alone; click beside it and the shot is back. The list of shots shows each with a picture; the small pictures under View show what each kind of view makes of the place at the playhead.
- **Objects** ([tracking](tracking.md)): "Find everyone" (through the shot) and "In this frame" look for people, animals, vehicles and boats; "Mark one" takes clicks (with Alt for what does not belong to it) or a box.
  Then *Aim* points the camera at an object, *Follow* keeps it in the picture from the playhead on, and *Track shot* does so for the whole shot, as keyframes that can be changed and undone. The dots at the end of a row go to it, rename it or remove it. Objects are kept in `NAME.objects.json` beside the project.
  Outlines or boxes with their names are only on the page, never in a render. The search needs the networks: `uv sync --extra track`, then `uv run tools/track/models.py`. It is slow on a busy computer; everything else works meanwhile.
- **Sound:** the level of the clip's own sound, for each shot, and music under the whole film. **Voices, Wind and Everything else** are a level each for what is in the recording, 0 to 200, and 100 is as recorded. You hear them while it plays, too: when you change one, the sound of that shot is first taken apart, once, which takes about as long as the shot, and until then it plays as recorded. They need a network that is fetched once:
  `uv sync --extra sound`, then `uv run tools/sound/model.py` ([how](own/sound.md)). "Add" beside Music takes a song from your computer, or one used before, and keeps a copy in `projects/music`. The lane at the foot of the timeline is the whole film
  with the song's waveform. Click it to go there, drag the song to move it, its ends to trim it. It plays along when the speaker beside Play is on. Every volume has a speaker, too: a click silences it, another brings back what it was. "Quieter while
  people talk" turns the music down by 70 %. Under More: where in the song to start, its length, and repeating it.
- **The line at the top** is for the whole project: the small world goes back to all clips; beside it the name and whether it is saved, then Save (the small arrow: under another name), the shape, Look around, Before | after, undo and redo, Info, Help, Render. Rest the mouse on anything to read what it does.
- **The line under the picture** plays, sets keyframes and marks a cut: one button (key I) at the first frame to leave out, the other (O) where the picture comes back. Then "Cut out" (X) and "Keep only" stand above the stretch on the timeline.
  The dots at its end hold what is set once: stay in the shot, lines for thirds, steering carries on, dragging sets keyframes, and how good the paused picture is.
- Tabs at the side: Timeline (shots, cuts, speed, fades, keyframes), View, Objects, Color & effects, Sound, Corrections. The round **i** beside Help shows what the file is and its projects, and closes again. The buttons 16:9, 4:3, 1:1, 3:4 and 9:16 set the picture's shape, so that you aim at what you will get (upright it shows as much from side to side as it did from top to bottom, and more above and below); all sizes, codec and sound are under Render. Both hold for the whole project. A new project is a flat 1920x1080 view; for a 360° video choose
  "Whole sphere" under View. Help lists the keys.
- The page says left / right and up / down where project files and the command line say `yaw` and `pitch`; the tooltips name both.
- **Render** opens what to make: the whole film or each shot, only this shot, or this frame as a PNG. The renders under way are listed there, and the button shows how far the one at work is.
- The page takes its tint from the clip's sky, and the colour of what is pressed from the strongest other colour near the horizon. Under Color & effects it is grey, so that it does not fool the eye.
- **Save** writes a [project file](projects.md) to `projects` in the `--out` folder, the same as `instant render` takes. Renders go to `--out` too, in a folder for each project, and never replace a file.
- Card pictures and small copies are kept in `~/.cache/instant`, small copies up to 1 GB; delete it whenever you like. Your clips are only read, with one exception, which asks first:
- **Recording date** (under i) corrects the date inside a camera file after a wrong clock. It shows the change, writes only exactly that when you confirm it, one clip at a time, and can take it back ([how](date.md)).

## Small tools

```bash
uv run instant sheet clip.insv sheet.jpg                         # the clip in one picture: time down, directions across
uv run instant suggest clip.insv -o plan.json                    # a project with shots where something moves
uv run instant player film.mp4 --play                            # a page beside a 360 video that plays it as a sphere
uv run instant date clip.insv --set 2026                         # corrects the recording date; writes only with --write
```

[Small tools](small-tools.md) and [the recording date](date.md) say more. `instant date` is the only command that ever writes to a camera file.

## Options

The SDK's colour sliders are `--exposure`, `--highlights`, `--shadows`, `--contrast`, `--brightness`, `--blackpoint`, `--saturation`, `--vibrance`,
`--warmth`, `--tint` (-100 to 100) and `--definition` (0 to 100, local contrast), for `frames`, `video` and `photo` and on the web page.

`--view perspective|fisheye|small-world|magic-ball|panini` makes an ordinary picture out of the sphere, of any `--size`. `--yaw`, `--pitch`, `--roll`, `--fov` (from top to bottom)
and `--distance` (how far the camera is behind the centre) change it. `--keys moves.json` moves it, easing from each keyframe to the next; what a key leaves out stays as before:

```json
[{"time": 0, "yaw": 0}, {"time": 4, "yaw": 90, "fov": 60}]
```

A key can also say how the view gets to the next one: `"move": "ease"` (the default), `"linear"`, `"smooth"` (without stopping at the keys between) or `"hold"`.

The times are seconds of the clip. All of this works for photos too, but for the movement. On the web page, aim with the mouse.

`instant find clip.insv --at 12.5` lists the people, animals, vehicles and boats of a frame, wherever on the sphere, with direction and size, and shapes that stand apart, such as a rock in the sea.
With `--from 5 --to 40` it follows each of them all through that stretch, also when it is hidden for a while. `--picture all.jpg` draws them in with boxes, outlines and names, `-o NAME.objects.json` keeps them.
`instant track clip.insv --at 12.5 --yaw -58 --pitch -8 -o keys.json` follows what is in that direction, a bag or a kite as well (`--box 10x20` where a point leaves unclear what is meant), and writes the keyframes that keep a view on it:
`instant video clip.insv out.mp4 --view perspective --keys keys.json`. It says when it lost it.
Our own, with networks that are fetched once: `uv sync --extra track`, then `uv run tools/track/models.py` ([how](tracking.md)).

`--accessory` says what was in front of the lenses: `lens-guard-a`, `lens-guard-s`, `lens-guard-as`, `dive-case-air`, `dive-case-water` or `nd-filter`, as far as the camera has it.
`auto`, the default, finds out as the SDK can: from the clip's notes, a sensor in the camera, or pictures of the clip, and says what it found and by what. Telling a dive case in the pictures
takes the SDK's classifier, so on X5 and X4 Air name the SDK's folder with `--sdk` or `INSTANT_SDK`; without it that is left out, and a line says so ([how](sdk/accessories.md)). `none` assumes nothing, as the SDK does by default.

Not the SDK's but our own is `--enhance natural` or `--enhance vivid`, with `--enhance-strength` 0 to 100: it sets brightness, contrast and colour by what is in the
picture ([how](own/enhance.md)). It is off by default, and with it the pictures are no longer those of the SDK.

`--look hdr` and `--look bw` are ready-made looks, our own as well, with `--look-strength` 0 to 100 ([how](own/looks.md)). For clarity there is `--definition`.

`--deflicker auto|50|60` is our own too: it takes away the bands that flickering lamps leave in short exposures, worked out from the clip's exposure times and gyro
([how](own/deflicker.md)). **Tested on simulated light only**, as we have no clip with such lamps. Off by default; with it the SDK's deflicker is left out. `auto` changes only what it
recognises. `50` and `60` (the mains' Hz) remove without asking, so use them only where you see bands: `60` at 30 or 60 frames a second and `50` at 25 or 50, where `auto` cannot tell bands from the scene.

`--defog 100` is our own as well: it takes off the grey veil of a fogged or smeared lens ([how](own/fog.md)). Off by default, for videos of 24 seconds or more.

The SDK's colour plus, defringe and deflicker are neural networks that we do not have, only what is around them. `--sdk-colorplus`, `--sdk-defringe` and
`--sdk-deflicker` (videos only, and only where the camera noted flickering lamps) run the networks in your own copy of the MediaSDK 3.2.0 for Linux, in a process of its own: name its folder, the one with `lib` and `bin/models`, with
`--sdk` (also for `instant web`) or the environment variable `INSTANT_SDK`. See [how](sdk/defringe-colour-plus.md). So does the AI stitch, `--stitch sdk-ai` ([how](sdk/ai-stitch.md)). Its other uses are `--accessory auto`, which reads one small file of it, and `--denoise` for photos taken at ISO 400 or more; below that it needs none.

`--sound-voices`, `--sound-wind` and `--sound-rest` set how loud people, wind and everything else are in the clip's own sound, 0 to 200; 100 leaves it as it is. For talk in the wind try `--sound-wind 0 --sound-rest 30`.
Our own, with a network that is fetched once: `uv sync --extra sound`, then `uv run tools/sound/model.py`. The first time takes about as long as the sound, after that it is quick ([how, and what it cannot do](own/sound.md)).

`--music song.mp3` puts a song under a video, with `--music-level` and `--sound-level` (of the clip's own sound) 0 to 100, `--music-from` (second of the song), `--music-at` (second of the video), `--music-fade 1,3`, `--music-repeat`, and
`--music-duck 70`, which turns it down by 70 % while people talk. Our own ([how](own/music.md)). Several songs: in a [project file](projects.md#music).

`--stitch template` keeps the seam still. `--stitch optflow`, the default as in the SDK, moves it to where the two lenses agree.
`--direction-lock` lets the view follow the camera's heading, smoothed.
`--stitch dynamic` does that with block matching. `--fusion`, with any of them, evens out the lenses' colours at the seam.

`--stitch auto` is optical flow that stops before it pulls both lenses past the end of their pictures. Without that, near things below the camera, such as the hand that holds it, can get a dark line ([how](own/auto-stitch.md)). Our own, so not the default.

`--stitch parallax` is our own and experimental: a stereo network finds the distance at the seam, and near things are drawn once instead of twice. Known limits: what is nearer than about 9 cm is cut, edges can be jagged, and a wrong distance tears the picture. It is slow and needs a model file ([how](own/aiflow.md)).

Optical flow builds on the frames before, so a picture depends a little on the frame the run started at; the SDK has this too.
The web preview starts at the frame it shows.

Without `--crf` or `--preset` the encoder's settings are the SDK's: x264 or x265 at the bitrate of the clip's first video track, and the
sound encoded anew. `--10bit` makes 10 bit H.265 from a 10 bit clip. As in the SDK, the video has one frame more than the clip: the
last picture comes twice. H.264 files depend on the number of processors, as the SDK's do.

`--fast` has the graphics chip encode, in H.265 at the same bitrate, with the chip's low power encoder where it has one. Everything before the encoder stays as it is. The file is not the one
that the SDK's encoder makes, but on average it is nearer to the stitched picture. That encoder knows no bitrate, only a fixed quality, so instant chooses a new quality about every second: the first seconds can be some way off the
bitrate, and a group of pictures can be shorter than a second. Without such a chip `--fast` makes H.264 with less care. `instant render` has it, too. `--codec hevc_vaapi` is the chip's usual encoder, also for a project file;
it is slower than `--fast`. How much both gain: [where the time goes](speed.md).

`uv run` needs nothing else to be quick, but with a C compiler (`cc`), `pkg-config` and the headers of ffmpeg's libraries (on Ubuntu `gcc pkg-config libavformat-dev`) instant builds a few small libraries when they are
first used, for decoding, encoding, the lens maps and the searches. Without them it does the same in another, slower way. Settings for looking into trouble: `INSTANT_NATIVE=no` (none of these), `INSTANT_KERNELS=ffmpeg` (the older programs for the graphics
chip), `INSTANT_STITCH=ffmpeg` (ffmpeg stitches), `INSTANT_DECODE=cpu`. The pictures are the same with all of them.
`INSTANT_DEVICE=part of a name` picks one of several graphics chips, or the processor where that has an OpenCL driver; there the pictures differ in the last bits ([how much](install.md#what-it-was-tested-on)).
`uv run instant doctor` says what this computer has and what works.

## What matches the SDK

With the SDK run on the same computer (Intel GPU, software decoding), 1024x512 pictures, clips from X4, X4 Air, X5 and X6:

- pictures with the template, optical flow and dynamic stitch, with and without FlowState: every pixel equal;
- the colour sliders on top of that: every pixel equal;
- the AI stitch, colour plus, defringe and deflicker, with their networks run in your copy of the SDK: every pixel equal;
- video, whole clips: every decoded frame and every sound sample equal, also with H.265, a bitrate of your own, and 10 bits.

Another GPU may round differently, both here and in the SDK.

- photos (`.insp`): every pixel equal, and the JPEG files byte for byte;
- direction lock, lens guards and dive cases, and clips with other colour spaces: every pixel equal.

Flat views use the projections of the SDK's viewer. That viewer cannot be run on its own, so there is no picture to compare with;
[flat views](sdk/flat-views.md) says what was checked.

Not there yet: HDR photo sets.

To see what a change does to the colours, there is a [colour report](colour-report.md): chosen moments of your own clips before and after, side by side, with numbers. It judges nothing.
