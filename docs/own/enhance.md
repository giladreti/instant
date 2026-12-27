# Automatic enhancement (our own)

`enhance`, `kernels/enhance.cl`. **Not the SDK's colour plus**, and never the default: the two give different pictures. What the SDK does is in
[defringe and colour plus](../sdk/defringe-colour-plus.md); nothing of its network was used or imitated here, its pictures were only looked at.

## The problem

A 360 picture is exposed for everything at once: the sun, the sky and the shade under a tree. So the ground is often dark and flat, contrast is low where
there is haze, and what lies in the shade is blue, because the sky lights it. A good correction depends on the picture. In a video it must also not flicker, and
in an equirectangular picture it must not count the stretched sky and ground for more than they are, nor show where the left edge meets the right.

## What it does

All decisions come from a copy of 512x256, so a preview and a 5760x2880 export get the same ones. Rows count by the area they have on the sphere.

| Step | Kernel | |
|---|---|---|
| Copy | `shrink`, `widen` | mean of the pixels, then 16 bits |
| Measure | `shares`, `greys` | the part of the sphere below each brightness; the mean colour of nearly grey things |
| Decide | `curve` | a brightness curve: black and white point, middle brightness 40 % of the way to 0.45, shadows opened where there are many, bright skies held back, or grey snow and walls lifted where nothing is bright, some contrast, mostly in the darker half. A colour balance that takes half of a blue cast away and 15 % of a warm one, at most 8 %. All bounded; in the dark nothing is opened |
| Over time | ffmpeg's `tmix` | curve and balance are the mean of the last 30 frames |
| Smooth copy | `means_across` ... `fits_down` | a [guided filter](https://arxiv.org/abs/1505.00996) of 11 degrees, wider towards the poles, round the sides |
| Apply | `enhance` | the curve on the smooth brightness; detail kept and a little increased, but not differences below 0.01 to 0.04, which may be noise; what is nearly blown out gets hardly any brighter; livelier colours, the pale ones more than the vivid, the hues of skin 30 % as much; a bright sky gets bluer by getting darker, not by blowing out its blue; colours out of range lose colour, not hue; mixed with the original by the strength |

    instant video clip.insv out.mp4 --enhance vivid --enhance-strength 70

Off by default; also on the web page, with the preview. There are two styles, the numbers of `enhance.STYLES`. The table above is `natural`, the restrained one.
`vivid` goes further, on average 70 % of the way to the SDK's colour plus in local contrast (the aim was two thirds). The user asked for it to be closer to the SDK's:

- more contrast, colour and detail; brightness goes 60 % of the way to 0.45, and shadows open further;
- dark things in a bright picture, such as black clothes on snow, keep nearly all of their brightness (`TOE`);
- whether a difference is detail or noise is decided in the small copy, where noise is averaged away, so that more detail does not mean more noise (`SMOOTH`);
- skies, clouds, skin and hard edges get much less of the extra detail: else fair skies turn stormy, faces wrinkled and edges get outlines (`GENTLE`);
- blue gets a little less of the extra colour (`SKY`), and what is nearly grey none (`PALE`).

Its place is before the colour sliders and after the SDK's colour plus, should both be on. `render._chain` learned one thing for it: a step may be a chain of ffmpeg filters.

## What else there is

Checked on 26 December 2026. "Stated": the licence file or text on the project's own page; whether weights learned from research-only pictures may be used freely is
not settled by a licence on the code, and nobody states it.

| | How | Licence of code and weights | Trained on | Verdict |
|---|---|---|---|---|
| [Image-adaptive 3D tables](https://github.com/HuiZeng/Image-Adaptive-3DLUT) | a small network mixes 3 tables, 2.4 MB | Apache-2.0 | FiveK | tried |
| [AdaInt](https://github.com/ImCharlesY/AdaInt) | the same with uneven nodes, 2.5 MB | Apache-2.0 | FiveK, PPR10K | tried, the best of the networks |
| [SepLUT](https://github.com/ImCharlesY/SepLUT), [CLUT-Net](https://github.com/Xian-Bei/CLUT-Net) | smaller tables | Apache-2.0; CLUT-Net: no licence found | FiveK, PPR10K | the same family, the same data |
| [LUTwithBGrid](https://github.com/WontaeaeKim/LUTwithBGrid), [SVDLUT](https://github.com/WontaeaeKim/SVDLUT) | tables that differ by place, 0.7 to 1.9 MB | Apache-2.0 | FiveK, PPR10K | newest (2024, 2025); tried |
| [LLF-LUT++](https://arxiv.org/abs/2510.11613) | table and a learned local Laplacian filter | MIT ([LLF-LUT](https://github.com/fengzhang427/LLF-LUT)) | FiveK, HDR+ | the paper itself warns of flicker in video |
| [ICELUT](https://github.com/Stephen0808/ICELUT), [DualBLN](https://github.com/120326/DualBLN) | tables | **none stated** | FiveK | not tried: no licence |
| [IAT](https://github.com/cuiziteng/Illumination-Adaptive-Transformer), [HVI-CIDNet](https://github.com/Fediory/HVI-CIDNet), [Retinexformer](https://github.com/caiyuanhao1998/Retinexformer) | networks over all pixels | Apache-2.0, MIT, MIT | mostly pictures taken in the dark | for another problem, and heavy at 5760x2880 |
| [Zero-DCE++](https://github.com/Li-Chongyi/Zero-DCE_extension) | a curve per pixel | **non-commercial** (CC BY-NC) | its own | not tried: made for dark pictures |
| [Exposure correction](https://github.com/mahmoudnafifi/Exposure_Correction) | network | **research only** | FiveK | not tried: MATLAB only |
| Local Laplacian filters, exposure fusion | a pyramid of the whole picture | methods | | the guided filter gives what is needed here for less |

The data: [MIT-Adobe FiveK](https://data.csail.mit.edu/graphics/fivek/) may be used "solely for your own research purposes" and not for "commercial advantage"
([1](https://data.csail.mit.edu/graphics/fivek/legal/LicenseAdobe.txt), [2](https://data.csail.mit.edu/graphics/fivek/legal/LicenseAdobeMIT.txt));
[PPR10K](https://github.com/csjliang/PPR10K) is for non-commercial research and says so of "any portion of derived data" too.
So every network of this family that is ready to use rests on one of the two.

## Compared

Frames 0 to 29 of ten clips (X4 five, X4 Air two, X5 two, X6 one; sun, dusk, shade, snow, rooms) at 1024x512. `levels` is the
simple baseline, stretch and power per picture; AdaInt got the picture with rows of equal area. Ranges are over the clips, for the last frame.

| | SDK | natural | vivid | AdaInt | levels |
|---|---|---|---|---|---|
| Noise in flat parts, times the original's | 1.40 to 2.34 | 0.97 to 1.29 | 0.86 to 1.22 | 0.55 to 1.38 | 0.97 to 1.43 |
| the same in dark ones (7 clips) | 1.12 to 2.83 | 0.99 to 1.31 | 0.39 to 1.24 | 0.77 to 1.61 | 0.68 to 1.51 |
| Largest step between two frames of the mean brightness added, levels of 255 | 0.21 to 5.13 | 0.01 to 0.44 | 0.01 to 0.89 | 4.5 and 5.6 (2 clips) | 0.01 to 12.94 |
| Sphere with a channel at its end, against the original, points of % | -35.1 to +14.9 | -16.1 to +0.2 | -16.1 to +0.3 | -38.0 to 0.0 | 0.0 to +1.9 |
| Sphere that is black, % (original 0, X6 0.6) | 0.02 to 1.5 | 0 to 0.7 | 0, X6 0.1 | | |
| Colourfulness (mean chroma in Lab), times the original's | 1.18 to 1.49 | 0.96 to 1.20 | 1.02 to 1.37 | 0.99 to 1.53 | 0.88 to 1.24 |
| Local contrast (mean difference of two blurs, 1.5 and 12 pixels), times the original's | 1.32 to 1.59 | 1.01 to 1.17 | 1.18 to 1.50 | | |
| Hue of blue sky, degrees (8 clips) | -6.9 to +6.9 | -1.7 to +1.6 | +0.4 to +3.2 | -4.5 to +2.3 | |
| Hue of skin-coloured things, degrees (4 clips) | +0.8 to +8.5 | -1.1 to +0.1 | -1.0 to +0.1 | +1.6 to +7.2 | |
| Step at the left and right edge over the steps beside it (original 0.75 to 1.39) | 1.01 to 1.49 | 0.80 to 1.35 | 0.84 to 1.33 | 0.90 to 1.36 | 0.92 to 1.32 |

`vivid` goes on average 70 % of the way to the SDK in local contrast (45 to 92 % by clip) and 85 % in colourfulness, but unevenly: beyond the SDK on the X4 forest and the balcony,
hardly at all on snow. AdaInt and `levels` were measured earlier, on 25 frames of the first X4 Air clip and 19 of the second X5 clip.

Time on an Intel Iris Xe at 5760x2880, while other work used the computer: 21 to 25 ms a frame for all kernels together at
their best, 27 to 32 ms typically. The clip rendered through ffmpeg equals the kernels run alone but for rounding by 1 in under 0.02 % of the pixels (4 frames).

Read with care: brightness and colour have no right answer. The SDK is the strongest: deeper skies, brighter rooms, much local contrast, and it also amplifies noise the most and
has visible steps where a new table comes in. Ours is calmer in all of that. AdaInt turns white into light grey (its pictures have no white left), makes skies paler
in most clips and shifts skin towards yellow indoors.

## Limits

- It does not know what is in the picture. What it takes for skin is a hue, so wood and sand are treated alike.
- A picture whose colours are pale, such as snow under clouds, gets hardly any more colour, where the SDK gives it a third more.
- The noise in shadows it opens is more visible, in `natural` by up to a third.
- It looks back 30 frames, whatever the frame rate. After a sudden change of light it needs a second; at a cut it would too, but a clip has none.
- The picture has 8 bits as with the colour sliders, so a smooth sky that is stretched can show steps.
- An export that starts in the middle has no past: its first second can differ a little from the same second of a whole export.

## The networks, given what ours has

The project is for personal use, so quality decides, not the licence. AdaInt, LUTwithBGrid and SVDLUT, all with their FiveK weights for sRGB, were run in numpy on the ten clips, 30 frames:
the picture given with rows of equal area, the tables averaged over 30 frames, with a strength. The port was not compared with the authors' own programs. The grids of the two newer ones are
meant to differ by place. In the published kernels, CPU and CUDA, the place is `x_ / (width - 1)` in whole numbers, so 0 everywhere but in the last column and row; hence each of the three is one
colour table per picture. The mix takes brightness and colour from AdaInt's table and keeps the rest of `vivid`: detail, noise, skin, sky, white and black.
[Exposure correction](https://github.com/mahmoudnafifi/Exposure_Correction) was not run: it is MATLAB, with the model in MATLAB's own format. Left out for want of any licence: ICELUT, DualBLN, CLUT-Net.

| | SDK | vivid | AdaInt | LUTwithBGrid | SVDLUT | AdaInt with our protection |
|---|---|---|---|---|---|---|
| Largest step, tables not smoothed | | | 0.33 to 6.12 | 0.26 to 4.06 | 0.24 to 5.65 | |
| Largest step, smoothed | 0.21 to 5.13 | 0.01 to 0.89 | 0.07 to 1.93 | 0.04 to 1.79 | 0.12 to 2.27 | 0.07 to 1.71 |
| Noise in flat parts | 1.40 to 2.34 | 0.86 to 1.22 | 0.56 to 1.40 | 0.72 to 1.93 | 0.72 to 1.39 | 0.89 to 1.28 |
| Sphere that is black, % (original 0, X6 0.6) | 0.02 to 1.5 | 0 to 0.1 | 0 to 3.7 | 0.4 to 5.4 | 0.3 to 5.9 | 0 to 0.7 |
| Sphere that is white, % (original 0 to 2.2) | 0 to 2.4 | 0 to 2.2 | 0 to 1.2, none in 6 clips | 0 | 0 to 0.1 | 0 to 2.2 |
| Colourfulness | 1.18 to 1.49 | 1.03 to 1.37 | 0.98 to 1.55 | 0.95 to 1.58 | 0.96 to 1.50 | 1.10 to 1.37 |
| Local contrast | 1.32 to 1.59 | 1.18 to 1.50 | 1.02 to 1.34 | 1.04 to 1.24 | 1.07 to 1.22 | 1.25 to 1.63 |
| Hue of skin-coloured things, degrees (4 clips) | +0.8 to +8.5 | -1.0 to +0.1 | +1.8 to +7.4 | +3.3 to +5.8 | +3.1 to +6.2 | -0.4 to +1.3 |

- Smoothing takes away most of the flicker, so that is no reason against them.
- As they are, they are worse than `vivid`: the sun and clouds turn grey, blue skies pale, skin yellower, dark things in rooms black. LUTwithBGrid also draws a patch with an edge into the sky against the sun.
- AdaInt is the best of the three. With our protection its faults are nearly gone, and in the forest and before the dark rock it takes away haze better than `vivid`. Rooms come out darker (X6: mean 110,
  `vivid` 120), and its steps are larger than those of `vivid`.
- `vivid` stays the better one to start from: steadier, less noise, brighter rooms, no weights to carry. The mix is close, and a matter of taste. It is a trial in numpy at 1024x512, not part of the program.

## If a network should be trained

`enhance` works without a network; no network is connected. Training one of our own would be the way to a look like somebody's own, for instance the user's: a table network like the ones above (0.3 to 0.6 million
weights, 256x256 with rows of equal area) that sets tables for `enhance`, trained on

- the user's own clips with corrections the user made, 200 to 500 pictures: the only data that has the wanted taste;
- [HDR+](https://hdrplusdata.org/dataset.html) (CC BY-SA 4.0, 3640 bursts, the raw and the finished picture) to begin with; its authors say they mean it for science mostly;
- the same pictures with brightness, balance and colour spoiled at random, turned round the vertical axis, and a loss on the change between frames.

An estimate, not measured: a table network this small sees a 256x256 picture in milliseconds, so some hours on a rented GPU, or a night or two on this computer without CUDA.
The gain over the present method would be in taste, not in faults removed.
