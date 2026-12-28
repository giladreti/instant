# Own defringe

**Not the SDK's.** An opt-in method of our own (`src/instant/defringe.py`, `kernels/defringe.cl`, `kernels/lateral.cl`), deterministic and in OpenCL.
What the SDK does is in [defringe and colour plus](../sdk/defringe-colour-plus.md).

## The problem

Two different things put false colour at edges:

- **Spilled light.** Where the sky is blown out, its blue and violet spread over the dark things in front of it (axial colour error of the lens,
  blooming, clipping). On the X4 clip leaves next to the sky have B-G of 60 to 75; 50 pixels further, at 5760x2880, the same leaves have 0. Violet at the rim, blue further in.
- **Lateral colour error.** The lens images red, green and blue at slightly different sizes: blue on one side of a thing, orange on the other,
  growing towards the rim of the lens.

Measured in 55 clips and 38 photos, the largest shift of red or blue against green, in pixels of the colour planes (half the lens picture's resolution), from three pictures a clip:

| | Largest shift |
|---|---|
| X4, 48 of the user's clips, day, night and at sea, and all 38 photos | 0.13 at most, mostly 0.01: nothing to correct |
| X4, two clips at sea, probably by water on the lens guards | 0.5 to 1.3, but **not all the time**: 0.02 at other moments of the same clip |
| X4 Air (two clips), X5 second clip, X6 | 0.11 at most: nothing to correct |
| X5, first clip | **0.6 on both lenses**, from 0.65 to 0.9 of the half width; inside that nothing. 0.44 to 0.76 at each of five moments |

(One more file of the 51 on the X4's card is an empty recording.) Two X5 clips differ, and so do the two lenses of one camera. So this **cannot be a table per camera model**; most cameras correct it themselves.
Whether every clip of that X5 is like it is unknown: there is only the one, 3 seconds long.

## The method

**Spilled light** (`passes(strength)`, a pass after the stitch, 0 to 100):

1. Blown out light is what is close to white in a picture a quarter the size. Blurred by 24 pixels at 5760 wide (more sideways towards the poles; around the
   wrap) it says how much light can have spilled on a pixel. That is the most the correction may take.
2. Colours of pixels *without* light near them are gathered in cells of 32 pixels and 8 steps of brightness, and spread to where there are none.
3. A pixel near light that is bluer than its brightness is further away moves towards that colour. Brightness is kept, so sharpness is too.
   Magenta, red, green and yellow stay, and so do bright blues, which may be sky, and things that are as blue far from the light.

There is no switch that a frame could flip and nothing carried between frames.

**Lateral** (`measure(clip)`, then `lateral(...)` before the stitch): pictures of each lens are cut into tiles; in each, red = a green + b + a shift d(green)/d(radius)
by least squares, and the median by radius, strong edges counting more, is the shift. It is measured twice, the second time in the corrected planes. Only the colour planes are changed.

A lens has its error always, water on it does not, and few edges prove nothing. So a picture counts only if it has 100 tiles with edges near the rim, and a lens is corrected only
if **every** picture that counts, of eight over the clip, shows 0.3 pixel or more, and at least two different ones do. The first one that shows less ends the search, and so do three that do not count.
With the median of three pictures alone, as at first, the two clips at sea would have been "corrected" by up to 1.3 pixels, also where they had no error.
Of 371 pictures from good lenses that count, none shows more than 0.22; those of the bad X5 show 0.44 and more.

Left alone, though they may need it: clips with a single keyframe, as other frames take seconds each to get, and clips with lens pictures of 1920x1920, as the X6 clip has, where too few tiles count.

## Results

Frame 0 of the X4 clip and of the second X5 clip, 5760x2880. The first rows are over dark pixels within 30 pixels of blown out light, in units of 0 to 255; the change of
real colours is the mean distance in Cb, Cr.

| | None | SDK | Ours, 50 |
|---|---|---|---|
| X4: blue left | 22.3 | **17.1** | 18.4 |
| X4: violet left | 0.64 | 0.45 | **0.28** |
| X4: red sleeve, orange helmet, yellow cloth changed by | | 0.9, 1.9, 0.8 | **0.0, 0.0, 0.0** |
| X5: blue left | 7.9 | **6.9** | 7.3 |
| X5: violet left | 0.71 | 0.62 | **0.53** |
| X5: blue tank, helmet, sky, clouds changed by | | 1.3, 2.8, 0.8, 1.6 | **0.0, 0.7, 0.0, 0.2** |
| Strength of brightness edges, X4 and X5 | 1 | 0.999, 0.999 | 1.000, 1.000 |
| X4, 30 frames: mean change of colour from frame to frame | 4.02 | 3.98 | 3.79 |

By eye: on the X4 clip violet trunks and twigs turn grey, where the SDK leaves some violet; the SDK turns the leaves greener, ours greyer. On the
X5 clip the SDK dulls the blue tank and patches of blue sky between twigs, ours does not. "Blue left" also counts things that are blue, so 0 is not the aim.
Green fringes: none found in the clips, and nothing is done about them.

Lateral, on the first X5 clip, in flat views across the seam (1920x1080, 80 degrees): false colour at strong edges goes from 27 to 15, 33 to 17 and 25 to 17 of 255 where it changes anything.
Orange and blue rims get about half as strong; next to clipped light more of them stays. **At normal size one has to look for it**; enlarged it is plain. Nothing got worse in these views.
With all shifts 0 the output is that of the plain stitch, byte for byte.

Time on Intel Iris Xe: 42 ms a frame at 5760x2880 for the pass, 4 ms for both lenses' colour planes. In whole exports of 50 frames on a busy machine the graphics chip took about 10 ms more a frame (132 and 117 against 124 and 106).
The measurement, on that busy machine: 1 to 2 s where nothing needs correcting, 15 s for the X5 that does (about twice that when it was busier). Once per clip, and never for an X4.

## Other ways

| | How | Licence | Verdict |
|---|---|---|---|
| Chroma mean ([RawTherapee](https://rawpedia.rawtherapee.com/Defringe), Emil Martinec) | colour far from its surroundings becomes a weighted mean of them | GPL 3 | tried in a version of our own: good on thin twigs, but fringes 50 pixels wide *are* the surroundings; changes red, orange and blue edges, 1 % of the orange helmet by more than 50 |
| [Chang and others 2013](https://doi.org/10.1109/TIP.2012.2228489), [Eboli 2023](https://www.ipol.im/pub/art/2023/443/) | 1D filters make the edges of red and blue like those of green | [code](https://github.com/teboli/chromatic_aberration_filtering): MIT, says its page | tried from the paper's description: made for narrow fringes; leaves violet, changes colours everywhere |
| [darktable, chromatic aberrations](https://github.com/darktable-org/darktable/blob/master/src/iop/cacorrectrgb.c) | red and blue from green, by the local colours of bright and dark | GPL 3 | read, not run; the idea of separate references by brightness is in ours too |
| [Lensfun](https://lensfun.github.io/calibration-tutorial/lens-tca.html) | red and blue scaled by a polynomial of the radius, from a table per lens | not looked at | a table per model does not fit, see above |
| [Kim and Park 2008](https://researchr.org/publication/KimP08-15) and [patents](https://patents.google.com/patent/US7577292B2/en) | violet hue next to clipped light, made grey | | the same signs as in ours; full text of the paper not read |
| [DCA-LUT, AAAI 2026](https://arxiv.org/abs/2511.12066) | network of 0.13 M parameters, 5D table | no code, weights or data found | the only network made for this. The paper claims 176 ms at 4K on an RTX 3090 |
| [CAST-LUT](https://arxiv.org/abs/2511.06764) | network for purple flare | its repository was not there (404) | not usable |
| [Eboli and others 2022](https://github.com/teboli/fast_two_stage_psf_correction) | blind deblurring and a small network for red and blue | MIT, says its page | for blur; the authors say it does not fully restore purple fringes. Not run |

**Training** is not worth it now: there is no public data of real fringes with their truth, the only candidate would be made up fringes, and those can as well be modelled directly.

Violet spill computed onto two pictures that have little of their own, so the truth is known. Mean colour error where light spilled, and more than 100 pixels or so from it:

| | None | Chroma mean | Chang | Ours, 50 |
|---|---|---|---|---|
| X4 Air city: near light | 9.0 | 7.4 | 7.3 | **5.5** |
| elsewhere | 0.01 | 0.53 | 1.95 | 0.05 |
| X6 room: near light | 11.7 | 10.0 | 9.8 | **9.6** |
| elsewhere | 0.00 | 0.03 | 0.54 | 0.00 |

The gain in the room is small: the spill lies on light walls there, which ours spares because they may be sky (68 % of the blue stays; 53 % in the city).

## Limits

- A small thing that is blue or violet all over, right in front of a blown out sky, loses part of its colour: the dark blue lining of the helmet in the X4 clip does where it touches the sky.
- Blue on bright leaves (above about half the brightness) mostly stays, as it cannot be told from sky.
- Magenta fringes stay, for the sake of magenta things.
- Orange rims are corrected only by the lateral part, and beside clipped light not fully.

## How it is connected

The pass goes in front of the sliders, as the SDK does it, or a raised exposure looks like blown out light.

The lateral part belongs to `--defringe`, at any strength: `cli.settle` asks `cli.lens_colour`, which puts the tables in `clip.lateral`, or None. `render._run` then has the lines of `defringe.lateral` between the upload
(or our deflicker) and the stitch, for videos and frames, and so for the web page's full-quality picture; `Photo.stitch` corrects the decoded picture (`in_photo`). With None nothing in the graph differs.
`--plain`, `--no-defringe` and `--sdk-defringe` leave it out, and so does the quick preview. `instant` says so when it corrects a clip.

- An **X4 is not measured at all** (`GOOD`), as none ever needed it: its clips cost no time.
- Other cameras are measured once per clip; the result is kept in `~/.cache/instant`.
- The stitches that look at the pictures see them uncorrected: they go by brightness, which is the same. Fusion sees colours, but means of large areas.
- Not tried on a real photo that needs it: there is none. Tested on a made-up one.
