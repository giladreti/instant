# instant

Turns Insta360 clips (`.insv`) and photos (`.insp`) into finished films: 360 video, or ordinary flat video aimed afterwards. In a browser editor, or on the command line. Everything runs on your own computer.

[![The walkthrough film](docs/media/walkthrough.jpg)](docs/media/walkthrough.mp4?raw=true)

*Three minutes: how two round pictures become one film. Click to download the film (77 MB), as GitHub does not play videos from a repository.*

## Start

**Windows:** on this page choose *Code*, *Download ZIP*, and unpack it. In its folder `tools\windows`, double-click *Check this computer*, then *Start instant*. They fetch everything else.

**Linux,** or Windows in a terminal, with [uv](https://docs.astral.sh/uv/):

```bash
uv sync
uv run instant doctor                                  # what works on this computer, and what repairs the rest
uv run instant web ~/Videos --out ~/Videos/exports     # the editor: http://127.0.0.1:8360/
uv run instant video clip.insv out.mp4                 # or straight to a 5760x2880 video
```

[Installing, step by step](docs/install.md), for Windows and Linux, with what it was tested on.

## The web editor

![The editor: a path along a ridge at dawn, three shots at the side, and under the picture the globe, the line of the camera with its keyframes, and the film](docs/media/editor.jpg)

- **A folder of small worlds.** Run the mouse over one, and it opens into its pictures and runs through the clip; sort, filter, star, and render several projects in one go.
- **Steer while it plays.** Drag the picture and the way you look is recorded as keyframes. Or set keyframes one by one.
- **A real timeline:** shots, cuts, speed, fades, one film out of many shots, undo. The line above it is the way of the camera, and a globe shows where it looks.
- **Music:** a song under the film, with its waveform to drag and trim; it goes down while people talk.
- **Live colours,** and a line across the picture for before and after.
- **A quick draft while it plays, full quality when it stops:** the same stitch as the finished video.
- Only this computer can reach the page, and it loads nothing from the internet. Your clips are only read.

## It finds people, and follows them

![Hikers above the sea, each with an outline](docs/media/found.jpg)

`instant` looks in every direction at once and finds people, animals, vehicles and boats, and shapes that stand apart, such as a rock in the sea. Each gets a box, an outline and a name.
Click one, and the camera keeps it in the picture, also after it was hidden for a while. What has no name, a bag or a kite, you mark yourself.

![The sphere with the frame that follows a hiker, and the flat picture beside it](docs/media/follow.jpg)

```bash
uv run instant find clip.insv --at 12.5 --picture found.jpg
uv run instant track clip.insv --at 12.5 --yaw -58 --pitch -8 -o keys.json
uv run instant video clip.insv follow.mp4 --view perspective --keys keys.json
```

The networks run on your computer too; [fetch them once](docs/tracking.md): `uv sync --extra track`, then `uv run tools/track/models.py`.
In the editor the outlines follow while the clip plays; where one is not worked out yet, you see a box.

## Film first, aim later

| | |
|---|---|
| ![A fisheye view, and where it lies on the sphere](docs/media/fisheye.jpg) | ![A small world](docs/media/small-world.jpg) |
| **Fisheye:** `--view fisheye` | **Small world:** `--view small-world` |

Also flat, Panini and magic ball. Keyframes move the view, with a soft start and stop or in one smooth glide.

## A film as a file

An edit is a small text file: which seconds of the clip, where the camera looks and when, what is cut out, what plays faster, which colours. You can write it by hand or with a script, let an AI agent write it, or make it
in the web editor, which saves the same file. So an agent can prepare a film, you open it in the editor and change what you like, and either of you renders it.

```json
{
  "instant": 1,
  "clip": "clip.insv",
  "options": {"enhance": "vivid"},
  "shots": [
    {
      "name": "walk", "start": 10, "end": 24, "cuts": [[15, 17]], "fade": [0.5, 0],
      "keys": [
        {"time": 10, "yaw": -40, "pitch": -5, "fov": 80},
        {"time": 14, "yaw": 30, "move": "smooth"},
        {"time": 18, "yaw": 160, "fov": 60, "speed": 4}
      ]
    },
    {"name": "view", "start": 40, "end": 46, "keys": [{"time": 40, "yaw": 90}]}
  ]
}
```

Two shots: the first fades in, turns from the left to the right and on to the back while it zooms in, leaves out two seconds, and ends at four times the speed. The second looks to the right.

```bash
uv run instant edit clip.insv -o plan.json               # a first plan to change
uv run instant check plan.json                           # every mistake at once, or the shots and their lengths
uv run instant render plan.json --join film.mp4          # one film; add --preview for a quick look
```

All times are seconds of the clip, so a cut never moves a keyframe. [Everything a plan can say](docs/projects.md). For AI agents there is [a skill](.claude/skills/edit-clip/SKILL.md) that teaches them to look through a clip,
plan shots, check the framing and render.

## A better picture

![One frame as stitched, with vivid, with HDR, and in black and white](docs/media/looks.jpg)

- **Steady:** the shake is undone from the camera's own motion data, row by row, and the horizon stays level.
- **A clean seam:** near things are matched between the two lenses, so that they appear once. Several ways to stitch, for [when one fails](docs/what-to-use-when.md).
- **Lens guards, dive cases and filters** are recognised and corrected by themselves.
- **Denoise, defringe, and one exposure for both lenses,** on by default.
- **Fog on the lens** is measured and taken off. **Flickering lamps** can be evened out (so far tested on simulated light only).
- **Colour:** eleven sliders, `--enhance natural` or `vivid`, which look at the picture first, and the looks HDR and black and white.
- **10 bit** video, H.264 or H.265, and the clip's sound, with music under it if you like: `--music song.mp3`. Voices, wind and everything else have a level each ([how](docs/own/sound.md)).

## Rendered on the graphics chip

Stitching, colours and views run on the graphics chip through OpenCL, also on one built into the processor. It decodes the clip, too. Seam search, denoise's search and, unless you say `--fast`, the video encoder run on the processor.

On a laptop with Intel Iris Xe graphics (i7-1165G7) a 5760x2880 export with the default corrections makes about six frames a second, and with `--fast`, which lets the
chip encode as well, nearly ten. [Where the time goes](docs/speed.md).

## On the command line

```bash
uv run instant info clip.insv                                    # what the camera noted
uv run instant frames clip.insv folder --start 100 --count 5     # single frames
uv run instant photo picture.insp world.jpg --view small-world --size 2160x2160
uv run instant sheet clip.insv sheet.jpg                         # a whole clip in one picture
uv run instant suggest clip.insv -o plan.json                    # shots where something moves
uv run instant render plan.json --join film.mp4                  # a film from a project file
uv run instant player film.mp4 --play                            # watch a 360 video as a sphere
```

Coloured help in groups, a progress bar with the time left, a hint when a word is misspelt, and [Tab completion](docs/using.md) for fish, bash and zsh.

## Cameras

Tested with clips from the X4, X4 Air, X5 and X6. Not tested on real footage: dive cases on the X4, X4 Air and X6, and anything under water. HDR photo sets are not supported yet.

A few options, all off by default, use networks from Insta360's MediaSDK and need [your own copy of it](docs/using.md#options). Experimental: `--stitch parallax`.

## More

- [Installing](docs/install.md) · [Using instant](docs/using.md): every feature and option · [What to use when](docs/what-to-use-when.md)
- [Projects](docs/projects.md) · [Objects](docs/tracking.md) · [Small tools](docs/small-tools.md) · [Recording date](docs/date.md)
- [How Insta360's MediaSDK works, and how closely this follows it](docs/sdk/README.md) · [our own methods](docs/own)
- [How the film was made](film/README.md), and how to change it
- Tests: `tools/run_tests.py` runs what a change can touch, `--all` everything. Comparisons need captures that are not in the repository. [What is open](TODO.md)
