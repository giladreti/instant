# Colour sliders

Part of [what the SDK does](README.md); step 13a of the overview. Ours: `adjust`, `kernels/adjust.cl`. **Exact.**

`-exposure`, `-highlights`, `-shadows`, `-contrast`, `-brightness`, `-blackpoint`, `-saturation`, `-vibrance`, `-warmth`, `-tint`
(-100..100) and `-definition` (0..100). With all at 0 the filter is not made (a setter turns it on when its value is not 0).

`ins::PostFilterFactory::CreateColorAdjustFilter` (0x4fb9060) makes an `arvrender::ColorAdjustFilter`. Without CUDA its work is done
on the CPU, by `bcv::ColorAdjustmentCpu`: `ColorAdjustHandle::Process` (0x54719b0) reads the stitched texture back, calls `Preprocess`
(0x645da50) and `Run` (0x64936e0), uploads the result, and one GL draw copies it on. Nothing carries over between frames.

## The table

All sliders but definition act on a lattice of 9x9x9 colours, not on the picture. The nodes are `min(32 i, 255)`, in a 10 bit export
`min(128 i, 1023)` (`SetLUT3d` 0x645b0d0). `CalcGlobals` (0x6463e60, 16 bit 0x64642d0) runs the steps below over it, in this order whatever
the order of the options; each reads and writes whole numbers, so rounding adds up and has to be done the same way. `v` is slider/100,
`top` 255 or 1023, `y` the luma (.299, .587, .114) from 0 to 1. Results round half to even.

| Step | Code | What it does |
|---|---|---|
| Brightness | 0x64608f0 | up: `1-(1-y)^(1+v/2) - y`; down: half of `y^(1-v/2) - y`; divided between the channels, dark ones getting more (`_shares`) |
| Exposure | 0x646ebd0 | every channel times `1.86^v` |
| Highlights, shadows | 0x6464920 | highlights where `y > 2/3`, shadows elsewhere; a power of the distance to the end of that part; divided between the channels |
| Black point | 0x646bd40 | a curve through the luma, the difference added to all channels alike |
| Contrast | 0x646d620 | up: mixes with `1.2/(1+e^(-6.5(y-.5))) - .1`; down: with a flat curve in two halves; added to all channels alike |
| Warmth, tint | 0x6469480 | a shift along I and Q of YIQ, shortened so that no channel falls below 0 |
| Vibrance | 0x6465fb0 | saturation in HSL raised to a power; less where it is high already and for the hues of skin |
| Saturation | 0x646a7c0 | distance from the middle of the largest and smallest channel, in whole numbers |

Some steps compute in float and some in double, and powers are libm's `powf`, `expf`, `logf`, `pow`, `exp`; `adjust` keeps this.

The picture goes through the table by tetrahedral interpolation (`LUT3d::Apply` 0x5be00a0): from the node below, along the axis with
the largest rest first, the weighted differences summed in whole numbers, divided by 32 (128), rounded half to even.

## Definition

After the table (`CalcLocals` 0x6464740, 16 bit 0x6464830), local contrast from the luma `g` of the picture **before** the table:

1. `g` to an eighth of the size (`cv::resize`, bilinear: the mean of the middle four of 8x8 pixels), Gaussian blur of radius
   `min(w/8, h/8) / 10` (integer division), back to full size, bilinear: `s`;
2. every channel times `((g-s) k + g + 1) / (g + 1)`, `k` = 0.003 definition where `g >= s`, 0.006 definition elsewhere; cut at `top`, rounded.

8 and 10 bit differ here: 8 bit uses OpenCV's fixed point (luma weights of 15 bit, blur of 8, resize of 11), 10 bit has the luma in
float, the blur weights in 16 bit, and exact means rounded half to even.
Ours needs a width and height that divide by 8, as every size on the web page does; for other sizes it stops with an error.

## Depth, and picture against video

Pictures: the stitch is drawn to 8 bit and the sliders act on that. Video: the depth is that of the **export**, not of the clip.
Without a filter a 10 bit clip is stitched to 10 bit also for an 8 bit export (step 14). With the sliders on, an 8 bit export stitches to
8 bit, adjusts in 8 bit, and the copying draw then goes to the 10 bit target from which YUV is made (so 10 bits holding 256 levels).
Only a 10 bit export (`--10bit`) adjusts in 10 bit.

## Checked

- the table: 57 captures (every slider alone at -100, -37, 53 and 100, mixes; 8 and 10 bit), every value equal;
- interpolation and definition, every pixel of the pictures inside the SDK, 8 and 10 bit; blur and resizes against OpenCV for all sizes
  of the web page; the division for every strength, luma and smooth luma;
- all sliders on, two different sets: 3 pictures in a row and 3 frames as given to the encoder, on X4, X4 Air (2 clips), X5 (2 clips) and X6
  at 1024x512, optical flow, FlowState: 0 differences (`tests/test_adjust.py`);
- a 10 bit X6 export with four sliders, all 325 decoded frames, and the first 10 as given to the encoder (`tests/test_export.py`): 0 differences;
- one X5 picture at 5760x2880 with all sliders, template stitch: 0 differences (compared once, not in the tests).
