# Looks: HDR, and black and white (our own)

    instant video clip.insv out.mp4 --look hdr --look-strength 70

`looks`, `kernels/looks.cl`. Off by default, for videos, single frames, photos, flat views and projects, with 8 and 10 bits. On the web page under Color & effects. The idea and the names are `look360`'s; the method is new, because it can use the smooth copy that [enhance](enhance.md) has.

| Look | What it does |
|---|---|
| `hdr` | opens dark areas, holds bright ones back, brings out detail, more colour |
| `bw` | black and white with a firm contrast |

They come after `--enhance` and before the sliders, so the sliders change the look: `--look bw --warmth 20` is toned brown. Both `--enhance` and `--look` together is possible, but much of a good thing.

## How

1. A copy 512 pixels long is smoothed with enhance's guided filter: it says how bright the surroundings of each pixel are, and keeps edges. For the whole sphere it goes round the sides and counts by area; for a flat view it does neither.
2. `brightness ^ e`, where `e` depends on the surroundings alone: below 1 where they are dark, above 1 where they are bright. So an area gets lighter or darker as one, and the contrast within it stays.
3. What stands out from the surroundings is strengthened, with a limit. Less in clear skies, where it is noise, on skin, and next to hard edges, where it would glow. Fine differences count only when they are strong.
4. An S-curve, then colour: pale things get more, skin half as much. `bw` instead adds red, green and blue as 35, 55 and 10 %, as behind a light yellow filter: blue skies get darker, faces lighter.

Every frame is worked out by itself. Nothing is measured over the whole picture and nothing is carried along, so no jump can come from the look.

The numbers of both looks are in `looks.LOOKS`: `SHADOWS`, `HIGHLIGHTS`, `DETAIL`, `CONTRAST`, `COLOUR`.

## What the sliders do already

- **Clarity is `--definition`.** `look360`'s clarity and the SDK's definition are both local contrast. On five scenes at 1920x1080, difference of blurs against the original's:

  | Size of detail, pixels | up to 3 | 3 to 12 | 12 to 48 |
  |---|---|---|---|
  | look360's clarity at 0.3 | 1.13 | 1.02 | 1.00 |
  | `--definition 30` | 1.13 | 1.13 | 1.08 |
  | look360's clarity at 1 | 1.45 | 1.08 | 1.01 |
  | `--definition 100` | 1.42 | 1.41 | 1.28 |
  | `--look hdr` | 1.29 | 1.57 | 1.43 |

  The finest detail gains the same, larger things more. So there is no second slider. (`look360`'s was rebuilt in numpy from its formula for this.)
- **`--saturation -100` is black and white too,** but by the middle of the strongest and weakest channel, which makes blue skies light: in the scene with people, sky and forehead are 6 levels apart, with `bw` 18. For a plain grey picture it is enough.
- **`--shadows` and `--highlights` are one curve for the whole picture.** They lift dark spots in bright places as well and flatten; `hdr` goes by the area.

## Checked

- From frame to frame, 30 frames of the canyon and 30 of the boat at 1280x720, levels of 255. The brightness a look adds to the whole picture changes by at most 0.35 from one frame to the next (`hdr`) and 0.25 (`bw`);
  `--enhance vivid` 0.58, the picture itself 1.41. Within blocks of 8x8 pixels the picture changes 1.6 to 1.8 times as much as the original, about as much as its local contrast is raised: moving water and leaves get livelier. By number
  only; nobody has watched a film of it yet.

- The same pictures as before without `--look`, byte for byte: a video with the defaults, one with `--enhance vivid`, a photo.
- A 10 bit export stays 10 bit.
- `tests/test_looks.py`: black and white stay, brighter stays brighter, the sides of the sphere meet, noise on a wall grows by less than 1.4 times.

## Limits

- Beside a hard edge between two even areas the tone changes softly by up to a tenth of the step. Not seen on the ridges of the test scenes.
- What is blown out stays white; HDR here means a look, not more light than the camera caught.
- Opened shadows show more of the noise that is in them.
- A flat view is judged by itself: when it turns to something brighter, the look follows what is in it, area by area.
