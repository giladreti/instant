# Defringe and colour plus

Part of [what the SDK does](README.md); step 13b of the overview. **Not rebuilt.** Both are neural networks, and their model files are
encrypted: `bva::ModelDencrypt::DecryptModel` (0x58aa7c0) with `bva::Aes256`. We did not decrypt them, nor take the model from the SDK's memory.

Both run in MNN 2.8.1 inside the SDK. Without CUDA:

| | Model | Backend, precision | Input |
|---|---|---|---|
| Defringe | `defringe_hr_dynamic_7b56e80f.ins`, on X4 Air `defringe_air_hr_dynamic_6fbc2886.ins` (10 KB each) | OpenCL, low | 3x128x256 for a picture of 1024x512 |
| Colour plus | `colorplus_model.ins` (5 MB) | CPU, normal | 256x256 |

**Their results repeat** on this computer: defringe in 3 runs of 4 X4 pictures and 2 runs of 2 X4 video frames, colour plus in 2 runs of 3 pictures on each of
six clips, all without a differing pixel. So an exact match would be possible for whoever has the models.

## Order

`UpdateFilters` of the picture export (0x4faf030) and of the video export (0x4ff1020) make the same list: **colour plus, defringe, single
frame denoise (pictures only), [colour sliders](colour-sliders.md)**. The log prints it (`set post filters`).
Each is drawn from the picture the one before gave, at the depth of the export. Asking for defringe, denoise or deflicker on a 10 bit clip
turns the video export itself into a 10 bit H.265 one, and then colour plus and the sliders work in 10 bit too.

## Defringe

Removes purple fringes. First a detector looks whether there are any (`bac::DefringeDetector`, 0x5f44f70, 0x5f45ef0, 0x5f441d0): it marks
pixels by their colour, with a rule per camera type, searches blocks of `3 max(w, h) / 1440` around them in the network's small input,
and counts the marks in 10x10 or 20x20 fields, rows weighted by the width of the sphere there. The `fringe_ratio` of the log is the largest mean of 2x2 fields.
From 0.01 on the picture has fringes, below 0.005 it has none, in between the last answer holds (none at the start).
The answer is kept for 500 ms of the clip. Without fringes the picture goes on unchanged:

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
- on X4 Air, X5 and X6 also in a step of its own after the render, `fcp::DefringeAlgoFilter` (0x50ffeb0, set up by `ConfigDefringeParam` 0x4ff0390), so
  after the sliders. It is left out for clips where the camera says that it removed the fringes itself.

So an 8 bit export of an X5 clip looks for fringes twice, the second time in the finished picture: with `-exposure 30` the second X5 clip
had a ratio of 0.005 (none) in the first place and 0.013 (fringes) in the second.

## Colour plus

`arvrender::ColorPlusProFilter`, made by `CreateColorPlusFilter` (0x4fb8dd0) with local contrast on and an interval of 5:

1. draw the picture at 256x256, read it back, run the network: a colour table of 33x33x33 (`ColorPlusProHandleImpl`, 0x547b330, 0x5479f70).
   Every fifth frame (in an X4 export at 0, 5, 10 and 15), and whenever two frames are 200 ms or more apart.
   A new table is mixed with the one before, so pictures depend on those before them;
2. draw the picture through the table, trilinear, mixed with the original by the strength (`-enable_colorplus` alone: 1);
3. draw it with a margin from the other side, 1110x512 for 1024x512;
4. local contrast on the CPU (`LocalContrastProHandle` 0x5493ce0), no network;
5. draw it back without the margin.

Without step 1 the others have nothing to work on, so they are not rebuilt either.
