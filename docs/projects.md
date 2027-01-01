# Projects: shots from a clip

`instant video` turns one stretch of a clip into one video. A **project** is a small text file that describes several: which seconds of the
clip, where the camera looks, what is cut out, what plays faster. You write it once, by hand, with a script or with an AI agent, and render it as
often as you like. The clip itself is never changed.

## In three commands

```bash
uv run instant edit clip.insv -o plan.json            # a project with one shot: the whole clip
uv run instant check plan.json                        # what is wrong with it, or its shots and their lengths
uv run instant render plan.json --join film.mp4       # all shots in one film
```

Change `plan.json` in a text editor between the first and the second.

## A full example

```json
{
  "instant": 1,
  "clip": "VID_20260101_120000_00_001.insv",
  "size": "1920x1080",
  "options": {"stitch": "optflow", "enhance": "vivid"},
  "shots": [
    {
      "name": "dolphins",
      "start": 1.2, "end": 24.6,
      "cuts": [[8, 10.5]],
      "view": "perspective",
      "keys": [
        {"time": 1.2, "yaw": -58, "pitch": -8, "fov": 92},
        {"time": 5, "yaw": -50, "move": "smooth", "speed": 2},
        {"time": 12, "yaw": 10, "move": "smooth"},
        {"time": 20, "yaw": 35, "fov": 60}
      ],
      "fade": [0.5, 1],
      "options": {"exposure": 20}
    },
    {
      "name": "tiny planet",
      "start": 30, "end": 34,
      "view": "small-world"
    }
  ]
}
```

What happens in "dolphins": the picture fades in at second 1.2 of the clip. The camera looks 58 degrees to the left and turns slowly right until second 5. From
there the clip plays twice as fast, until second 12, and the camera moves on without stopping at the key there. Seconds 8 to 10.5 are missing. From second 12 it plays at normal speed again. It
fades out during the last second. `instant check` says how long that is:

```
dolphins: 18.65 s, 1920x1080, 2 pieces
tiny planet: 4.00 s, 1920x1080
```

**All times are seconds of the clip**, never of the finished film (only music has those). So a cut or a change of speed never moves a keyframe.

## The project

| Name | Meaning |
|---|---|
| `instant` | always 1, the version of the format |
| `clip` | the clip or photo: relative to the project file, or a full path |
| `size` | `"WIDTHxHEIGHT"`. Without it, 1920x1080 for shots with a view and 5760x2880 for the whole sphere |
| `options` | for all shots, see below |
| `shots` | the list of shots; a film shows them in this order |
| `music` | songs under the film, see [below](#music) |

## A shot

All of these can be left out.

| Name | Meaning | Without it |
|---|---|---|
| `name` | the name of its file; every shot needs another one | `shot1`, `shot2`, ... |
| `start`, `end` | seconds of the clip | the whole clip |
| `cuts` | `[[from, to], ...]`, left out of the middle. The picture comes back at `to` | none |
| `view` | `perspective`, `fisheye`, `small-world`, `magic-ball`, `panini`, or `null` for the whole 360° sphere | `perspective` if a key has an angle, else the whole sphere |
| `keys` | where the camera looks and how fast the clip plays, see below | it looks straight ahead |
| `fade` | `[in, out]`, seconds from and to black and silence | no fades |
| `options` | for this shot only; they win over the project's | |

### Keys

| Name | Meaning |
|---|---|
| `time` | seconds of the clip, needed; each key later than the one before |
| `yaw`, `pitch`, `roll` | degrees: to the right, up, the camera turned to the left |
| `fov` | degrees from top to bottom, 1 to 179; smaller is closer |
| `distance` | how far the camera stands behind the centre, 0 to 1.8 |
| `move` | how it gets to the **next** key: `ease` (the default: starts and ends gently), `linear` (steady), `smooth` (one flowing curve through all keys that `smooth` connects, without a stop) or `hold` (stays, then jumps) |
| `speed` | how fast the clip plays from this key to the **next**, 0.5 to 20; 1 by default |

- An angle that a key leaves out stays as in the key before. `speed` and `move` do not: they go back to 1 and `ease`.
- One key alone is a camera that does not move. To turn across the back, go on counting: from yaw 170 to 190, not to -170.
- Before the first key the clip plays at speed 1; the last key's speed holds to the end. So a whole shot at 4x has one key at its start: `{"time": 0, "speed": 4}`. That works for the whole sphere too, where keys have only
  `time` and `speed`.

**From one view into another without a cut.** `perspective`, `fisheye` and `small-world` are one camera with different numbers, so keys can lead from one to the next within a shot. Leave `view` out and write the numbers:

```json
{
  "instant": 1,
  "clip": "VID_20260101_120000_00_001.insv",
  "shots": [
    {
      "start": 10, "end": 17,
      "keys": [
        {"time": 10, "yaw": 0, "pitch": -5, "fov": 80, "distance": 0},
        {"time": 12, "yaw": 0, "pitch": -90, "fov": 137, "distance": 1},
        {"time": 14},
        {"time": 16, "yaw": 150, "pitch": 5, "fov": 75, "distance": 0}
      ]
    }
  ]
}
```

It looks ahead, rises into a small world (`pitch` -90, `fov` 137, `distance` 1), stays there for two seconds and comes down in another direction. Fisheye is `fov` 75, `distance` 0.6. `panini` and the whole sphere need a shot of their own.

### Options

Those of `instant video` ([using instant](using.md), [what to use when](what-to-use-when.md)) without the two dashes, with the same defaults: `"exposure": 20`, `"stitch": "template"`. Those without a value are
`true` or `false`: `"plain": true`, `"denoise": false`, `"flowstate": false`.

- `codec`, `bitrate`, `10bit`, `crf` and `preset` can only stand in the project's options: a film has one encoder.
- `"sound": "none"` in a shot makes it silent. `copy` does not exist here, as copied sound cannot be cut.
- `"sound-level": 30` makes the clip's own sound quieter, 0 to 100: for the film in the project's options, for one shot in that shot's.
- `"sound-voices"`, `"sound-wind"`, `"sound-rest"`, 0 to 200 each, do so for parts of it: people, wind and rumble, everything else. `{"sound-wind": 0, "sound-rest": 30}` is a good start for talk in the wind.
  They work on the sound as it was recorded, before cuts and speed, and need a network ([how](own/sound.md)).

### Music

`music` is a list of songs, or parts of songs, under the film of all shots. It runs on over cuts, changes of speed and from shot to shot:

```json
{
  "instant": 1,
  "clip": "VID_20260101_120000_00_001.insv",
  "options": {"sound-level": 50},
  "shots": [
    {"name": "harbour", "start": 2, "end": 14, "view": "perspective"},
    {"name": "boat", "start": 20, "end": 32, "view": "perspective", "options": {"sound-level": 100}}
  ],
  "music": [
    {"file": "music/song.mp3", "from": 12.5, "level": 60, "fade": [1, 3], "duck": 70}
  ]
}
```

| Name | Meaning | Without it |
|---|---|---|
| `file` | the song: relative to the project file, or a full path. mp3, m4a, flac, wav, ogg and whatever else ffmpeg reads | needed |
| `at` | second **of the film** at which it begins | 0 |
| `from` | second **of the song** to begin with | 0 |
| `length` | how many seconds of it | to the end of the song or of the film |
| `level` | 0 to 100, a part of the amplitude: 50 is clearly quieter, 10 is faint | 100 |
| `fade` | `[in, out]` in seconds | none |
| `repeat` | `true`: from the same place in the song again when it is over | `false` |
| `duck` | how many percent quieter it gets while people talk; 70 is a good start | 0 |

- Songs may overlap. Keep them beside the project, in a folder `music` for example, and both can be moved together.
- Voices are looked for in the clip's own sound, and what else has a pitch and comes and goes can be taken for one ([how](own/music.md)).
- With music a limiter keeps the sum from clipping; where nothing is too loud it changes nothing. Without music the sound is the same as ever, sample for sample.
- A shot rendered as a file of its own has the music of its place in the film.

## Rendering

```bash
uv run instant render plan.json                       # exports/dolphins.mp4 and "exports/tiny planet.mp4"
uv run instant render plan.json -o folder --shot dolphins
uv run instant render plan.json --join film.mp4       # one film; nothing is encoded twice
uv run instant render plan.json --preview             # to look at moves and cuts: at most 960 wide, template stitch, no denoise and the like
uv run instant render plan.json --size 3840x2160
```

- A file that is there already is replaced, but only once the new one is finished.
- A shot without cuts, speeds and fades gives the same pictures and sound as `instant video` with the same options.
- The stitch and the denoiser look at neighbouring frames. After a cut they start afresh, as nothing before it belongs to the picture.
- **Sound** keeps its pitch when the speed changes, and is silent above 4x.
- Fast stretches leave frames out, slow ones show them several times: no pictures are invented, so a camera move is less fluid in slow motion. Every frame between start and end is still drawn, so a stretch at 20x takes as long
  to render as one at 1x.
- If one shot of a film needs 10 bits (denoise on a 10 bit clip, for example), the whole film has them.

## Several pictures from a photo

`clip` can be a photo (`.insp`). Each shot then is a picture, `NAME.jpg`, with at most one key and no times:

```json
{"instant": 1, "clip": "IMG_20260101_120000_00_002.insp", "size": "2160x2160",
 "shots": [{"name": "planet", "view": "small-world"},
           {"name": "face", "keys": [{"yaw": 40, "pitch": 5, "fov": 50}], "options": {"exposure": 10}}]}
```

## When something is wrong

`check` and `render` list every mistake at once, each with its place, counted from 0:

```
instant: shots[0]: unknown name 'strat', did you mean 'start'?
shots[2].keys[1].time: 4 must come after the key before it, 5
shots[2].options.exposure: exposure must be a whole number from -100 to 100
```

## From Python

```python
from instant import project
data = project.load("plan.json")                       # plain dicts and lists; project.new(clip) makes one
data["shots"][0]["end"] = 20
project.save(data, "plan.json")
plan = project.check(data, folder=".")                 # ValueError with the lines above
paths = project.render(plan, "exports", join=None, progress=lambda n, total: ..., note=lambda text: ...)
```

Nothing in it prints, except that ffmpeg's own errors go to stderr. The samples of all shots pass through `project._sound` before they are encoded; there the music is mixed in.
