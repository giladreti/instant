# Defringe and colour plus

Part of [what the SDK does](README.md); step 13b of the overview. Both are neural networks with work around them. **Everything around the
networks is rebuilt and exact; the networks themselves run in the user's own copy of the SDK**, as black boxes.
Their model files are encrypted (`bva::ModelDencrypt::DecryptModel` 0x58aa7c0, `bva::Aes256`). We did not decrypt them, nor take the
key, the model, its graph or its weights from the SDK or its memory; only what goes into and comes out of the networks was looked at.

| | Model | Backend, precision | In | Out |
|---|---|---|---|---|
| Defringe | `defringe_hr_dynamic_7b56e80f.ins`, on X4 Air `defringe_air_hr_dynamic_6fbc2886.ins` (10 KB each) | OpenCL, low | y, u, v, float32 0 to 255, 3 x h x w; w and h a quarter of the picture's, up to a multiple of 16 | what to add to u and v, float32, 2 x h x w |
| Colour plus | `colorplus_model.ins` (5 MB) | CPU, normal | 256x256, bytes blue, green, red, bottom row last | a colour table, bytes blue, green, red, 33 x 33 x 33 |

The third network, `deflicker_86ccba0d.ins`, is run the same way; see [deflicker](deflicker.md).

Both run in MNN 2.8.1 inside the SDK. Their results repeat on this computer without a differing number. The SDK declares the memory of the
two defringe arrays as interleaved, but it is one plane after the other.

## Running the networks: `instant/sdknet.py`

`--sdk FOLDER` or `INSTANT_SDK` names the SDK's folder, the one with `lib` and `bin/models` (the .deb installs it as `/opt/MediaSDK-3.2.0-linux`).
A process of its own (`python -m instant.sdknet`) loads `libMediaSDK.so` and calls the two functions the SDK's filters call,
`bva::ColorplusContext::RunAutoLut` and `bva::DefringeInferContext::RunDefringeInfer`, arrays going in and out through pipes. The library
opens its models itself. Except for [photos](photos.md) of ISO 400 and more with `--denoise`, for which `sdknet.Photo` runs a third network in the same way, nothing else in instant needs the SDK, and nothing of it is in this repository.

- **Speed** of a 5760x2880 export of the second X5 clip, template stitch, on an i7-1165G7 with its own GPU: 240 ms a frame without the filters, 255 with colour plus,
  305 with defringe (two networks there), 340 with both. Before the first frame defringe takes about 10 s more, in every run, while its networks are opened
  for that size; at 1024x512 half a second.
- **How robust it is**: the functions are exported by name but are not in the SDK's headers. This works with MediaSDK 3.2.0 for linux64; with
  another version it can stop with an error, which instant reports. The library cannot take instant down with it.
- **A network of your own** can take the place: `colorplus.passes` and `sdkdefringe.passes` take any function with the same arrays;
  `sdknet.Colorplus` and `sdknet.Defringe` describe them.

**Licence.** The archive `MediaSDK-3.2.0-20261026-linux64` has no licence terms: none of the words licence, copyright, agreement or terms, in English or
Chinese, is in `README.txt`, `README.en.txt`, `include/`, `example/`, or the control file and `postinst` of the .deb, and there is no licence file in the .deb.
The outer archive `Linux_CameraSDK-2.2.4_MediaSDK-3.2.0.zip` has none for the parts we looked into either (CameraSDK linux-x86_64, InsMetaDataSDK).
So nothing there says whether results of the networks may be used, for example to train another one. If there are terms, they are elsewhere, such as
on the page where the SDK was applied for. Look there before training on them.

## Order

`UpdateFilters` of the picture export (0x4faf030) and of the video export (0x4ff1020) make the same list: **colour plus, defringe, single
frame denoise (pictures only), [colour sliders](colour-sliders.md)**. The log prints it (`set post filters`).
Each is drawn from the picture the one before gave, at the depth of the export. Asking for defringe, denoise or deflicker on a 10 bit clip
turns the video export itself into a 10 bit H.265 one, and then colour plus and the sliders work in 10 bit too.

## Defringe

`instant/sdkdefringe.py`, `kernels/sdkdefringe.cl`. For pictures it works on the CPU, on the drawn picture, whose first row is the bottom one:

1. **To YUV**, whatever colour space the settings name: OpenCV's 14 bit numbers, `y = (4899 r + 9617 g + 1868 b + 8192) >> 14`,
   `u = ((b - y) 9246 + 8192) >> 14, + 128`, `v = ((r - y) 11686 + 8192) >> 14, + 128`, with u and v from the first pixel of each two by two.
2. **Small**: each plane by itself with `cv::resize`, bilinear, to the network's size.
3. **Detector** (`bac::DefringeDetector`, 0x5f44f70, 0x5f45ef0, 0x5f441d0), on the small planes. A pixel counts if `y <= 179`, `u > max(150, 0.2 y + 130)`, `v > 95` and, up to
   `3 max(w, h) / 1440` pixels (960 if the picture is not 2:1) to the left, right, top or bottom, there is one with `y > 179`, `u > 127`, at least 50 brighter and with u at least 10 lower.
   They are counted in 10x10 fields, rows weighted by the width of the sphere there. The `fringe_ratio` of the log is the largest mean of 2x2 fields.
   From 0.01 on the picture has fringes, below 0.005 it has none, in between the last answer holds (none at the start); half of that for 3:2 pictures.
   The answer is kept for 500 ms of the clip. The code has two more camera types with other numbers, but the SDK asks for this one ("X5") on every camera.
4. **Network**, if there are fringes; else the picture goes on unchanged.
5. **Apply**: the two planes of the result to the size of u and v, bilinear, added, rounded; back to RGB with 22970, -11700, -5638 and 29032 in 14 bits.
   Because of this way there and back about 90 % of the pixels change a little, not only the fringes.

The resizing of float numbers is Intel's IPP inside the SDK's OpenCV: `a + (b - a) w`, fused, with weights worked out in double precision,
but not fused in the columns left over after groups of four, except in the first and last rows (`kernels/resize.cl`, `instant/resize.py`).

| Clip | `fringe_ratio` at frames 0, 20, 60, 1024x512 | 3840x1920 | Changed |
|---|---|---|---|
| X4 | 0.038, 0.048, 0.023 | 0.073, 0.076, 0.050 | about 90 % of the pixels, by up to 132 |
| X5, second clip | 0.005, 0.033, 0.041 | 0.011, 0.026, 0.032 | about 90 %, by up to 118; at 1024x512 not frame 0 |
| X5, first clip | 0, 0, 0 | 0.001, 0.002, 0.002 | nothing |
| X4 Air, first clip | 0.008, 0.006, 0.006 | 0.008, 0.007, 0.007 | nothing |
| X4 Air, second clip | 0, 0, 0 | 0.0001 at most | nothing |
| X6 | 0, 0, 0 | 0.0001 at most | nothing |

Video export has it in two places:

- in the list above, as in pictures, but this filter exists for 8 bit only: in a 10 bit export (X6) it is not drawn;
- on X4 Air, X5 and X6 also in a step of its own after the sliders, `fcp::DefringeAlgoFilter` (0x50ffeb0, set up by `ConfigDefringeParam` 0x4ff0390).
  It works on the first YUV picture of [the export](video-export.md), before [denoise](denoise.md) and before that is drawn back to RGB (between its steps 2 and 3), with the
  same detector, asked every 500 ms, and the same network; the colours need no conversion there, only the changes added to u and v.
  It is left out for clips where the camera says that it removed the fringes itself: `remove_purple_fringing`, field 156 of the
  metadata, is 2, as in the first X5 clip and both X4 Air clips.
  In a 10 bit export it cuts the picture to 8 bits (`rint(v / 256)` of the 16 bit value, then times 256), not only in frames with fringes but
  also in those where the detector looks and finds none. So every 500 ms such a video has one frame with 8 bits. Ours too.

So an 8 bit export of an X5 clip looks for fringes twice, the second time in the finished picture. With `-enable_colorplus
-exposure 30 -definition 40` the second X5 clip had 0.0170 and 0.0390 (frames 0 and 13) in the first place, and 0.0122 and 0.0106 in the second.

## Colour plus

`arvrender::ColorPlusProFilter`, made by `CreateColorPlusFilter` (0x4fb8dd0) with local contrast on and an interval of 5:

1. draw the picture at 256x256, read it back, run the network: a colour table of 33x33x33 (`ColorPlusProHandleImpl`, 0x547b330, 0x5479f70).
   Every fifth frame (in an X4 export at 0, 5, 10 and 15), and whenever two frames are 200 ms or more apart.
   A new table is mixed with the one before, so pictures depend on those before them;
2. draw the picture through the table, trilinear, mixed with the original by the strength (`-enable_colorplus` alone: 1);
3. draw it with a margin from the other side, 1110x512 for 1024x512;
4. local contrast on the CPU (`LocalContrastProHandle` 0x5493ce0), no network;
5. draw it back without the margin.

`instant/colorplus.py`, `kernels/colorplus.cl`:

- the network's picture is one bilinear sample for each of its pixels; the network runs at frames 0, 5, 10 ...; a new table is `rint((new + old) / 2)`
  (weight 5 x 0.1), the first is taken as it is;
- the table is applied by the GPU's sampler, whose arithmetic was measured on 3 million values: 256 levels between two places, each of the two blue slices
  summed up exactly, times 0x1010101 / 2^32 for 1/255 (0x100401 / 2^30 for 1/1023), rounded to a float, then the two added; halves go up;
- the margin is a sixth of the shorter side in all, made even;
- the local contrast is `bcv::isp::DetailHpcCpu::LocalContrastDarkLightEqual` (0x5cf4c80): grey, made half, a guided filter on it (radius a twelfth of the
  height, eps 0.05 x 255², worked out on a still smaller picture), and then `c += (1424 min(128 - |g - 127|, 64) (g - smooth)) >> 17` for each colour.

## Checked

Our whole chain with the networks from the SDK, against the SDK, 1024x512. "All" is defringe, colour plus, `-exposure 30` and `-definition 40` together.
**No value differs in any of them:**

| | Pictures, optical flow stitch, 8 frames each | What the encoder gets, template stitch, 18 frames each |
|---|---|---|
| Defringe | X4, X5 (second clip), X4 Air | X4, X5, X4 Air, X6 (10 bit) |
| Colour plus | X4, X6 | X6 (8 bit) |
| All | X4, X5 | X4, X5, X6 (10 bit) |
| All and `-enable_denoise`, the SDK's video on one core ([why](denoise.md)) | X4 | X5 |
| Defringe after `-tint 100 -warmth -100 -contrast 100 -saturation 100`, which makes fringes in the X6 clip; without and with denoise | – | X6 (10 bit) |

Apart from that, on pictures of our own given to the SDK's functions: the defringe filter with both models and the local contrast at 1024x512, 1440x720,
1280x720, 1080x1080 and 1000x700, without a difference (`tests/test_sdk_filters.py`).

At 5760x2880, template stitch, encoder input, 6 frames in a row (`tests/test_full_size.py`), no value differs either: defringe on X4, X5 (second clip)
and, after the sliders of the last row above, X6 (10 bit); on the X4 Air both leave the clip alone, so its filtering is not checked at that size; colour plus on X4, X5 (second clip) and X6 (10 bit).

Not compared: clips with 200 ms or more between frames.
