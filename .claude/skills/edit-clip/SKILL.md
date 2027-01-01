---
name: edit-clip
description: Edit Insta360 360-degree footage (.insv clips, .insp photos) into finished flat or 360 video and pictures with the instant CLI of this repository - look at a clip, find and follow people, decide where the virtual camera points, write or refine a project file (shots, keyframes, cuts, speed, fades, looks, corrections), check the framing, render, and hand over to the person in the web editor. Use this whenever someone asks to review, reframe, cut, edit, grade, speed up, stabilise or render a clip or photo, to keep somebody in the picture, to pick angles or make a film from shots, to fix a soft, grainy, flickering or foggy picture, or to open the editor - also when they only name a clip or an SD-card folder and want something made from it.
---

# Editing a clip with instant

An Insta360 camera records everything around it. Editing means deciding where a virtual camera looks at each moment. That decision lives in a
**project file**: JSON with shots and keyframes. You write it, `instant render` executes it, and the person can open the same file in the web editor
and go on by hand. Clips are never changed.

You cannot watch video. You work from pictures: contact sheets, stills, and frames taken from quick test renders. Look at them with your image-reading
tool before you decide anything, and again before you report a result. A framing you have not seen is a guess.

Run it as `uv run --project REPOSITORY instant`, written `instant` below. `instant COMMAND --help` lists options, `instant help COMMAND OPTION` explains one.

## Directions and times: one system everywhere

Sheets, `find`, `track`, stills, project files and the editor all use the same numbers, so what you read in one you can write into another.

- **yaw** is degrees to the right, 0 ahead, ±180 behind. **pitch** is up. The horizon is levelled and shake is taken out already. That holds as long as the
  options that change directions are the same everywhere: `--no-flowstate`, `--direction-lock`, `--accessory`, `--plain`. Leave them at their defaults.
  Lens guards, dive cases and filters are found on every camera (X4, X4 Air, X5, X6) and named in a line, also by `instant info`; name one with `--accessory` only if the person says that line is wrong.
- **fov** is from top to **bottom**, not across: 60 shows 91 degrees across in 16:9.
- **Times are seconds of the clip**, never of the film. Only `--start` and `--count` of `frames` and `video` count frames.

## The loop

### 1. Find the footage

On an SD card the recordings are `DCIM/Camera01/VID_<date>_<time>_00_<n>.insv`, photos are `IMG_*.insp`. An `LRV_*.lrv` beside a clip is its small copy; it is
used by itself where a quick look is enough. `MISC/` holds only thumbnails.

```bash
instant info CLIP.insv                    # camera, size, frame rate, number of frames, what was on the lenses
```

Frames divided by the frame rate are the seconds: some clips are only a few seconds long. Shots may use the same seconds twice, for example for a planet at the end. A line such as
`lens-guard-a, as the clip notes` is information, not a mistake.

### 2. Look

```bash
instant sheet CLIP.insv review/CLIP.jpg --rows 8                      # time runs down, direction across
instant sheet CLIP.insv review/part.jpg --rows 10 --start 60 --end 90 --up=-20
instant find CLIP.insv --at 12.5 --picture review/found.jpg           # people, animals, vehicles, boats: yaw, pitch, size
```

Read the pictures. The yaw above a column of a sheet is the **middle** of that column; neighbours overlap, so somebody at an edge is in two of them. `find` can miss people, also large ones close by, so
look at its picture and not only at the list. Its numbers ("Person 3") are not kept by later commands: go by yaw and pitch.

**If the person's words fit several people or things, ask, and show the picture.** If you cannot ask, choose one and say which.

For a long clip make several sheets of a minute or two rather than one with minutes between its rows. Do not judge sharpness or the seam by a sheet.
Find **the person who carries the camera** on it first (`find` says "Camera holder") and keep them out of
flat pictures unless they are the subject. In a small world or the whole sphere they are always there.

One direction at one moment, as it will render; here second 12.5 of a clip with 30 frames a second:

```bash
instant frames CLIP.insv review/still --start 375 --count 1 --view perspective --yaw 75 --pitch -5 --fov 60
```

`instant suggest CLIP.insv -o FILE.json` proposes shots where something moves. It finds movement, not what is interesting: a list of moments to look at.

### 3. Write the project

Save it as `exports/projects/NAME.json`, or, if the person has the editor open with `--out OUT`, as `OUT/projects/NAME.json`: the editor finds it there.

```json
{
  "instant": 1,
  "clip": "/full/path/to/CLIP.insv",
  "size": "1920x1080",
  "shots": [
    {
      "name": "lookout",
      "start": 4, "end": 16,
      "view": "perspective",
      "keys": [
        {"time": 4, "yaw": 120, "pitch": -8, "fov": 65, "move": "smooth"},
        {"time": 10, "yaw": 135, "pitch": -10, "move": "smooth"},
        {"time": 16, "yaw": 150, "pitch": -10}
      ],
      "fade": [0.5, 0.5]
    }
  ]
}
```

- `"move": "smooth"` on every key gives one flowing move. The default, `ease`, stops at each key.
- To turn across the back go on counting: 170 to 190, not to -170.
- `cuts`, `speed`, other views (`fisheye`, `small-world`, `magic-ball`, `panini`, `null` for the whole sphere), looks and corrections: read
  [docs/projects.md](../../../docs/projects.md) before you use a name you have not used in this session. For a photo, every shot is a picture.

**Music** is a list beside `shots`: `"music": [{"file": "music/song.mp3", "from": 12.5, "level": 60, "fade": [1, 3], "duck": 70}]`. Its `at` and `length` are seconds **of the film**, `from` is of the song; `duck` turns it down while people talk. `"sound-level": 30` in
the options, of the project or of a shot, makes the clip's own sound quieter. Use only songs the person gives you, keep them beside the project, and say that you cannot hear the result ("Music" in `docs/projects.md`).
`"sound-voices"`, `"sound-wind"`, `"sound-rest"` (0 to 200, 100 as recorded) do so for parts of it; for talk in the wind begin with wind 0 and rest 30. They need a network and time ([docs/own/sound.md](../../../docs/own/sound.md)).

**To keep somebody in the picture, let the program follow them** instead of guessing keys:

```bash
instant track CLIP.insv --at 12.5 --yaw -58 --pitch -8 --from 5 --to 40 -o review/keys.json
```

The direction comes from `find` or a sheet, and may point at anything, also at a rock. The file is a list of keys: put it into the shot as `"keys"`, with `"start"` and `"end"` as
in `--from` and `--to`. `--fill 40` also zooms so that the thing fills 40 % of the height. It says when it lost the thing; look at those moments.
**The keys aim at the middle of the whole body, and have no `fov` without `--fill`.** Compare the height that `find` gives with your fov: if somebody near is taller than the picture, raise the pitch of the keys until the head has room,
and look at the end of the shot too.

`find` and `track` need
`uv sync --extra track` and, once, `uv run tools/track/models.py` (2 GB of downloads: ask before you start that).

**A tiny planet** is `"view": "small-world"`. Leave `fov` and `pitch` out: the view has its own, straight down and very wide. `yaw` turns the planet: that direction stands upright at the top, the opposite one hangs at the
bottom. The carrier is always in it and large; in 16:9 they fit best at the side, so choose a `yaw` about 90 degrees from theirs.
To fly from a normal view into the planet and out again in one shot, leave `view` out and give a key `"pitch": -90, "fov": 137, "distance": 1`, and the normal keys `"distance": 0` ("From one view into another" in `docs/projects.md`).

### 4. Check before the long render

```bash
instant check PROJECT.json                             # every mistake at once, or the shots and their lengths
instant render PROJECT.json -o review/try --preview    # small and quick: for moves, framing and cuts
ffmpeg -v error -i review/try/lookout.mp4 -vf "fps=12/16,scale=640:-1,tile=4x3" -frames:v 1 review/try.png    # 12 pictures of 16 s: write your length
```

Look at the frames: is the subject in the picture from start to end, is the head cut off, is the carrier, a strap or a hand in it, is there something at the shot's edges in time?
A preview has a simpler stitch and no denoise, so check the seam and the colours on a still with the project's real options.

### 5. Render

```bash
instant render PROJECT.json -o exports                 # one video per shot
instant render PROJECT.json --join exports/film.mp4    # one film
```

Rendering is slow: on the development machine, busy with other work, 6.3 s of film at 1920x1080 took 95 s, about 15 times its length, and a preview about half to two thirds of that. Tell the person before a long one,
run it in the background, one at a time. A file of the same name is replaced, so choose names that are not taken. Then take
frames from the **whole length** of the result, as above, and look at them. Report what you saw, not what you intended.

### 6. Hand over

```bash
instant web /folder/with/clips --out OUT               # http://127.0.0.1:8360/, this computer only
```

Start it in the background and give the person the address; if the port is taken, the editor may be running already, so use another `--port` and never stop theirs. In the editor a clip's
projects are under the round i beside Help. They drag the picture to aim, steer while it plays, cut on the timeline and press Save. **Read the file again before you change it**: it may hold their
work by then, and they must reload the project in the editor to see yours.

## What to choose

Defaults (stitch, lens guards, denoise, defringe, stabilisation) suit most clips. Change something only for a reason you can see.

- **Width decides sharpness**, not the output size. At 1920x1080 a fov of 60 or more is as sharp as the lens; at 3840x2160 it takes about 75, or the wide `fisheye` view. The table and what to
  do about soft, grainy, dull, foggy or flickering pictures: [references/picture-quality.md](references/picture-quality.md).
- **Move slowly and one way**: a few degrees a second, no wandering back and forth. The wider the view, the slower.
- **Colour is the person's taste.** Offer, do not decide: render the same still without and with `"enhance": "vivid"` or `"look": "hdr"` and show both side by side, with labels.
- Which stitch for things close to the camera: [docs/what-to-use-when.md](../../../docs/what-to-use-when.md).

## Rules for the footage

- **Never write to camera files.** `instant date CLIP --set ... --write` is the one command that does; use it only when asked for exactly that, and first show what it prints without `--write`.
- **Keep the action whole.** If someone asked for a moment, do not cut seconds out of it to hide a flaw. Reduce the flaw as far as you can and say what remains.
- **Do not overwrite their work.** Projects they edited and videos they rendered are theirs. Write tests into `review/`, and a changed version of their project under a new name unless they asked you to change it.
- **Footage stays on this computer.** Do not upload clips or frames, and do not put them into git.

## Reporting

Say which project and videos you made and where they are, what you checked by looking (which moments), and what is still not right. If a shot is soft because the subject needed a narrow
view, or the camera lost somebody for two seconds, say so rather than leaving it to be found.
