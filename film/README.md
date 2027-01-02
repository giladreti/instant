# The walkthrough film

A film of 3:04 minutes, 1920x1080 at 60 frames a second, that follows one frame through `instant`. The story is in [docs/walkthrough-plan.md](../docs/walkthrough-plan.md).
**Only code and text are kept here.** Footage, pictures, everything computed from clips, three.js and the music are made again with the steps below.

- `page/engine.js`: the stage (WebGL with three.js): the clock, the viewer (`eye`), motion blur, focus and grain, pictures, moving footage, spheres, flat views as in `src/instant/view.py`, lines that glow, captions
- `page/camera.js`: the camera, taken over from the user's older film
- `page/film.js`: the eleven scenes. Each is a function of its own second and keeps nothing from the picture before, so any moment can be drawn by itself
- `prep/`: the data of the scenes, from real clips with this project's own code
- `serve.py`, `draw.sh`: a server on this computer, and a headless Chrome that draws moments and hands the pictures back
- `make.sh`: the whole film, rough or final, or some scenes anew; `poster.py`: the picture with a play mark
- `check.sh`, `jumps.py`: sheets and numbers to judge a cut by; pictures that do not belong between their neighbours
- `music.py`: music and effects, 120 beats a minute, every scene begins on a bar
- `script.py`: writes [SCRIPT.md](SCRIPT.md), the film in words with the clip and the command behind every picture, and [captions.srt](captions.srt), out of the source. `make.sh` runs it
- `settings.sh`: where the clips, the data and the programs are

## From the clips to the film

Needs Google Chrome, ffmpeg, fluidsynth with `/usr/share/sounds/sf2/FluidR3_GM.sf2` (MIT licence), the Inter fonts in `/usr/share/fonts/opentype/inter` (SIL Open Font License, Debian package `fonts-inter`; neither is kept here),
and the project with its extra `track`. Put your own places into `film/settings.local.sh` (not in git), for example:

```bash
FILM_CLIPS=~/Pictures/clips          # the clips
FILM_DATA=/big/disk/film-data        # 4 GB for the rough cut, 9 for the final film. film/data without it
PY=$here/../.venv/bin/python
SLOT=$here/../tools/slot.sh   # optional: heavy work waits its turn
INSTANT_SDK=/path/to/the/sdk         # optional: for the still with the AI stitch
```

Then, from the project's folder. The times are those of a laptop with 4 cores and Intel graphics:

```bash
. film/settings.sh; mkdir -p $FILM_THREE && (cd $FILM_THREE && npm pack three@0.160.1 && tar xf three-0.160.1.tgz --strip-components=1)

$PY film/prep/lenses.py                       # scenes 1, 2, 4, 7: lens pictures, sound, motion, lens maps, where the lenses look
$PY film/prep/motion.py 1                     # scene 3: a shaken stretch, every frame                                     1 min
$PY film/prep/seam.py                         # scenes 4, 5: both lenses at the seam, and the flow
$PY film/prep/find.py frame shot              # scene 8: what the finder sees; people for the editor
$PY film/prep/follow.py walk crowd            # scenes 8, 9: `instant track` as it is typed on screen, and the outlines in every frame     10 min
film/prep/stitch.sh                           # all stitched pictures, with the command itself                             5 min
film/prep/footage.sh                          # the moving ones                                                            15 min
FULL=1 film/prep/footage.sh                   # the spheres at 5760x2880, for the final film only                          25 min
$PY film/prep/noise.py 5104,1328,640,368      # scene 6: seven frames, and where the denoiser found each block again
$PY film/prep/editor.py                       # scene 10: the real editor, used by a mouse, picture by picture             3 min
$PY film/prep/editor.py picture                # the editor in the project's README: editor.jpg, for docs/media                   1 min
mkdir -p $FILM_DATA/seq/lens && for i in 0 1; do ffmpeg -ss 4.6713 -i "$FILM_CLIPS"/VID_*_075.insv -frames:v 300 -map 0:v:$i -vf scale=1024:1024:flags=area -q:v 3 -start_number 140 $FILM_DATA/seq/lens/$([ $i = 0 ] && echo r || echo l)_%d.jpg; done        # scenes 1, 2

film/make.sh rough                            # 960x540 at 30: $FILM_OUT/rough_cut.mp4                                    15 min
film/make.sh final                            # 1920x1080 at 60: walkthrough.mp4, walkthrough_small.mp4, walkthrough.jpg   50 min
film/check.sh $FILM_OUT/rough_cut.mp4 sheets  # look at the sheets, then at the film
```

Any moment alone, with `$PY film/serve.py &` running (http://127.0.0.1:8179):

```bash
film/draw.sh a "still=tree:4@11,x:9@25"       # NAME:SCENE@SECOND of the scene (or NAME:SECOND of the film), to $FILM_OUT/NAME.png
```

## To change something

- **A caption:** the words stand in `page/film.js`, in `caption('...', u, from, to)` at the end of each scene, seconds of the scene. Then `film/make.sh rough 5` for scene 5: only that scene is drawn, 1 to 3 minutes, and joined into the rest
- **One scene of the final film:** `film/make.sh final 5`: about 1 minute for 4 seconds of film, and 10 for the smaller copy
- **A clip:** `prep/footage.sh` and `prep/stitch.sh` have one line per picture, the other scripts name theirs at the top. Remove the old folder or picture in `$FILM_DATA`, run the script with the picture's name, and set the frame numbers after `movie(` and the
  directions in `aim(` in `page/film.js`
- **The music:** `music.py`; chords, hits and flights stand at its top. `make.sh` makes it anew when the script is younger, half a minute. Without naming a scene no picture is drawn again
- **The length of a scene:** `length:` in `page/film.js`, an even number of seconds, and the same in `LENGTHS` and one chord for each 2 seconds in `music.py`; then name this scene and none else

For git the film goes once, as approved: `walkthrough_small.mp4` as `docs/media/walkthrough.mp4` and the poster as `docs/media/walkthrough.jpg`. Drafts never: git keeps every version for good.

## What is on screen

The user's own X4 clips only. What is larger than life says so in the picture: the shift by the lens guard (8 times), the turn of each row (20 times), the distance of the lenses in the drawing (6 times).
The finder of scene 8 is our own, not the SDK's.
In scene 10 two waits are shorter than in life: reading the clip, and the 2.5 seconds without a touch after which the picture grows.
