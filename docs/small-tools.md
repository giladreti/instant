# Small tools

Our own, none of them is in the SDK. They only read your clips.

## Contact sheet

```bash
uv run insv sheet clip.insv sheet.jpg                      # 8 moments down, 6 directions across
uv run insv sheet clip.insv sheet.jpg --rows 12 --columns 8 --start 60 --end 90 --up=-20
```

One picture of the whole clip. The seconds at the left and the yaws at the top are those of [project files](projects.md), so what you see there can be written into one. The picture is levelled like a render; `yaw 0` is
the middle of the stitched sphere. A photo gives one row.

It is drawn from the camera's small copy (`.lrv` beside the clip) with the quick stitch of the web page's draft, so do not judge sharpness or the seam by it. Without a small copy it takes the clip itself, and each
row is then the last key frame before its time; the label says the time that is really shown, and a frame is not shown twice.

## Shot suggestions

```bash
uv run insv suggest clip.insv -o plan.json                 # --shots 6 --length 6
uv run insv check plan.json
```

Writes a [project file](projects.md) with shots that look where something moves. **It finds movement, not what is interesting.** A flag in the wind counts; a view, or a person who stands still, does not. Look at every shot before you
render it. To open it on the web page, write it into `projects` in the `--out` folder: `-o exports/projects/plan.json`.

How it decides, five pictures a second of the small copy (one is made if there is none, and kept in `~/.cache/insv`):

1. The picture is levelled, then compared with the one before, degree by degree, without brightness. A shift of up to a degree does not count, so that a trembling hand and far things pass.
2. The same is done with directions fixed to the camera. Only what changed in **both** counts: scenery holds still in the first, a hand on the stick in the second.
3. Only from 20 degrees below the horizon to 45 above: further down are the ground and whoever carries the camera.
4. The clip is cut into parts of about `--length` seconds. In each, the direction with the most movement is compared with the usual one (the median over all directions). Below 1.6 times nothing is proposed.
5. The `--shots` parts that stand out most are kept; neighbours that look the same way within 40 degrees become one shot that follows.

Tried on X4 clips by eye. In a canyon it chose the person at the rope, the waterfall and the group on the bank. On a walk along a rock wall it proposed the wall three times: beside a walking camera whatever is near does move past. There it is
of no use.
