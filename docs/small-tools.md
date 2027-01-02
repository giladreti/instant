# Small tools

Our own, none of them is in the SDK. They only read your clips. The one that corrects the recording date has [a page of its own](date.md).

## Contact sheet

```bash
uv run instant sheet clip.insv sheet.jpg                      # 8 moments down, 6 directions across
uv run instant sheet clip.insv sheet.jpg --rows 12 --columns 8 --start 60 --end 90 --up=-20
```

One picture of the whole clip. The seconds at the left and the yaws at the top are those of [project files](projects.md), so what you see there can be written into one. The picture is levelled like a render; `yaw 0` is
the middle of the stitched sphere. A photo gives one row.

It is drawn from the camera's small copy (`.lrv` beside the clip) with the quick stitch of the web page's draft, so do not judge sharpness or the seam by it. Without a small copy it takes the clip itself, and each
row is then the last key frame before its time; the label says the time that is really shown, and a frame is not shown twice.

## Shot suggestions

```bash
uv run instant suggest clip.insv -o plan.json                 # --shots 6 --length 6
uv run instant check plan.json
```

Writes a [project file](projects.md) with shots that look where something moves. **It finds movement, not what is interesting.** A flag in the wind counts; a view, or a person who stands still, does not. Look at every shot before you
render it. On the web page the wand on the Timeline tab ("Suggest shots: movement") does the same, into a new project.

How it decides, five pictures a second of the small copy (one is made if there is none, and kept in `~/.cache/instant`):

1. The picture is levelled, then compared with the one before, degree by degree, without brightness. A shift of up to a degree does not count, so that a trembling hand and far things pass.
2. The same is done with directions fixed to the camera. Only what changed in **both** counts: scenery holds still in the first, a hand on the stick in the second.
3. Only from 20 degrees below the horizon to 45 above: further down are the ground and whoever carries the camera.
4. The clip is cut into parts of about `--length` seconds. In each, the direction with the most movement is compared with the usual one (the median over all directions). Below 1.6 times nothing is proposed.
5. The `--shots` parts that stand out most are kept; neighbours that look the same way within 40 degrees become one shot that follows.

Tried on X4 clips by eye. In a canyon it chose the person at the rope, the waterfall and the group on the bank. On a walk along a rock wall it proposed the wall three times: beside a walking camera whatever is near does move past. There it is
of no use.

## 360 player

```bash
uv run instant video clip.insv film.mp4
uv run instant player film.mp4 --play
```

Writes `film.html` beside `film.mp4`, a page that plays the video as a sphere: drag, or the arrow keys, to look around; wheel, two fingers or `+` `-` to zoom, out to a small world; space, `F` full screen, `M` sound, `R` ahead again. It is a
single file, needs a browser with WebGL 2 and loads nothing but the video. Keep both together when you copy them.

- **Opened by a double click, it asks for the video once.** Browsers do not let a page that is itself a file read another file, not even beside it. Choose the video in the dialog or drop it on the page; it stays on your computer. With `--play`,
  or from any web server, it starts at once. `--play` serves these two files, to this computer only, until Ctrl-C.
- Browsers play H.264. H.265 depends on browser and graphics chip, and 10 bit clips become H.265: the page says so when it cannot play one. `--no-denoise` gives H.264 (see [what to use when](what-to-use-when.md)).
- Only the whole sphere, twice as wide as high. A flat view is an ordinary video already.
