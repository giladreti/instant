# Own fog removal

**Not the SDK's.** An opt-in method of our own (`src/instant/fog.py`), `--defog` 0 to 100, off by default. The idea is from the older project `look360`; the measuring is stricter here.

## The problem

A fogged or smeared lens scatters the light around over whatever that part of it looks at: a grey veil. It keeps its place on the lens while the scene
moves behind it, and it is different on each lens.

## The method

**Measuring**, per lens and before anything is rendered:

1. A keyframe every 2 seconds, up to 25 seconds before and after, 360 pixels wide. In 60x60 places of the lens: the darkest thing there, as a share of the light around
   (a wide blur of the picture).
2. A clear place sees something nearly black sooner or later, a fogged one never does. The second darkest moment or so counts, so that a strap in front of the lens for a moment does not.
3. A place is left out if it saw only sky, if its brightness never changed, if its darkest thing has a colour, or if it is at the rim. It also has to look *filled*:
   under a veil the darkest thing is close to the mean of its place, among leaves and rocks it is not. A map whose strongest place is weak is dropped.
4. There is a map for every 10 seconds of the clip and a frame takes the mix of the two next to it. So the maps depend on the clip and the frame only, not on where the export starts.

**Subtracting**, in the decoded pictures, so that the seam search, the fusion and every stitch get the cleaned ones: map times the light around in this frame, in linear light.
Never more than 92% of the darkest thing near, so nothing turns black; less in bright places, nothing on white. Fine texture gains at most 1.25x contrast and colour 1.8x, as
under fog they are mostly the encoder's noise.

## Results

Lossless flat views with a 75 degree field, `--defog 100` against the default export, X4 clips, levels of 0 to 255:

| Clip | Mean change | Strongest | By eye |
|---|---|---|---|
| Canyon, wet rocks | -3.3 | -23 | clearly clearer |
| Canyon, people on a rope | -3.3 | -39 | clearly clearer; the heavy patch over one person stays |
| Canyon, boulder | -2.4 | -15 | rock clearer, the fog next to the bright sky stays |
| Zipline, clouds and mist | -1.1 | -25 | valley darker, clouds and mist as before |
| Smear, sun in the picture | -0.1 | -8 | hardly visible |
| Clear lens | 0 | 0 | the same bytes |
| **Clear lens, bare grey hill** | -0.5 | -20 | **false alarm:** shaded ground is darker than it should be |

- **Clear lenses.** Of about 30 more X4 clips without obvious fog, checked by their maps only, most give no map at all. Four hill walks give a very weak one (0.03 to 0.06, where real fog has 0.12 to 0.16), and the
  bare hill in the table a false one as strong as real fog. Four clips on a boat, facing the sun, give a map for the sunny lens; how those look when corrected was not checked.
- **Flicker.** Over 25 frames of two clips the correction strays from a smooth course by 0.2 to 0.3 levels (median), 0.8 at most places (95%).
- **Seam.** Where the lenses overlap the correction is 0.17 levels at most and their difference stays (26.3 to 26.2, 34.0 to 34.0, 9.6 to 9.7, 46.3 to 46.2, 18.0 to 18.0), so there is no new edge.
  Measured before the last tightening, which can only take less. Optical flow sees the cleaned pictures and can place an edge at the seam a little differently.
- **Speed.** About 8 seconds once for measuring a short export, a little more for each further 10 seconds, then 0.05 to 0.08 seconds a frame at 5760x2880, where a frame takes about 0.35 to 0.4 without it.
- **Kinds of clips.** Template, optical flow and dynamic stitch, with and without fusion, 8 bit (X4, X4 Air) and 10 bit (X6), the last two with a made-up map as those clips are too short to measure.
  The X4 clips have lens guards.

## What it cannot do

- Bring back sharpness: what the fog blurred stays blurred.
- Take off heavy fog next to bright sky, or fog at the rim of a lens.
- See all fog. Three canyon clips look foggy in places and little or nothing is found there. This is the price of leaving clear lenses alone.
- Work on photos, or on clips under 24 seconds: too little moves behind the lens to tell fog from mist. A camera that stands still has the same problem in a long clip.

## When to use it

When a part of the picture looks milky and the milky patch stays put while the camera moves. Try 100 and compare; take less if shaded ground gets too dark. Do not leave it on for every clip, because of the
false alarm above. `instant` says so when both lenses are clear.
