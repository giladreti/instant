# Colour report

What does a change do to the colours? `tools/colours/colour_report.py` renders chosen moments twice and puts them on one page, side by side, with numbers. It is for looking: nothing passes or fails, and no number is good or bad by itself.

```bash
cp tools/colours/colour_scenes.example.txt .work/scenes.txt              # then put your own clips in
uv run tools/colours/colour_report.py .work/scenes.txt -o .work/colours --after="--enhance vivid"
uv run tools/colours/colour_report.py .work/scenes.txt -o .work/colours --before="--enhance natural" --after="--enhance vivid"
uv run tools/colours/colour_report.py .work/scenes.txt -o .work/colours --before-code HEAD~3 --before="--enhance vivid" --after="--enhance vivid"
```

Then open `report.html` in that folder. Options need the equals sign. Without `--before-code` and `--after-code` the code is that of the working tree, with whatever is not committed yet. **The page and the folder show your footage:** keep them out of git.
`.work` is ignored.

## Scenes

A text file, one scene a line: a name, the clip or photo, the second, and options of `instant frames`: `--yaw`, `--pitch` and `--fov` to aim, and any other. Pictures are 1920x1080 unless `--size` says otherwise. `instant sheet` helps to find
directions. Paths may be relative to the file or start with `~`.

## The page

- At the top: which scenes changed most, which did not change in a single pixel, which could not be rendered and why, and a table of all.
- Then every scene, those that changed most first, the original always on the left. **With a line** lays the pictures on each other with a line to drag (or the arrow keys). **Full size** shows one pixel of the picture as one of the screen; both sides move together. A double
  click does that at the place clicked.
- It is a single file and loads nothing. The pictures in it are JPEG at quality 95 with full colour; the numbers come from the PNG files.

## The numbers

| | |
|---|---|
| Mean brightness | 0 to 255, weighted as in BT.709 |
| Contrast | standard deviation of the brightness |
| Local contrast | mean difference of two blurs, 1.5 and 12 pixels, as for [`enhance`](own/enhance.md) |
| Black, white | pixels with all channels up to 2, or from 253 |
| A channel at its end | pixels with any channel at 0 or 255 |
| Saturation | mean chroma in Lab |
| Greys | the mean Lab colour of what was nearly grey **before** (chroma below 6, not very dark or bright): how far it goes to magenta or green, yellow or blue |
| Noise in flat areas | in 16x16 tiles that had no detail **before**: standard deviation from second differences, the median tile |
| Largest difference | of any channel in any pixel, and where; the page can mark it |
| ΔE | mean distance in Lab (1976); scenes are ordered by it |

"Too few such areas": less than half a percent of the picture.

## Time

Rendered pictures are kept in the folder `pictures`, the 200 used last. A picture is made again only if its clip, moment, options, ffmpeg or the program's code (any `.py` or `.cl` file) have changed. So a second comparison with the same originals renders only one side, and after a change
of the code only the side of the working tree. Pictures of the same code are made by one process.

Measured on X4 clips while other work kept the computer busy (load 14 to 17): six scenes, twelve pictures, 85 s; the same again, 12 s, all of it for the numbers and the page. The first run with an old version of the code takes half a minute more, as numba
compiles it; its code stays in the folder `code`, so that later runs do not.

## What it does not show

- **Flicker and what builds up over time.** Each picture is a run of one frame. `enhance` normally averages its curve over 30 frames, and optical flow builds on earlier frames.
- **The colours of a 360 video.** These are flat views as `instant frames --view` makes them, and there `enhance` decides from what the view shows. In a whole sphere it decides from the whole sphere, so the same place can come out differently.
- What happens in the encoder of a video, and 10 bits: the pictures are the 8 bit PNG files of `instant frames`.
- Older code only knows the options of its time; a scene that it cannot render is listed with the reason. The ffmpeg and the Python packages are always today's.
