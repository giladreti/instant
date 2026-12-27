# The parallax stitch

Our own, opt-in, not the SDK's. Code: `src/instant/parallax.py`; tests: `tests/test_parallax.py`.

Experimental. Known limits, in short: **what is nearer than about 9 cm is cut, edges of near things are jagged, and a wrong distance tears the picture.**

## Use

`instant video|frames|photo ... --stitch parallax --parallax-model FILE`, also with `--accessory` and image fusion, and in the web UI
(`instant web --parallax-model FILE`; or the environment's `INSTANT_PARALLAX` for both). It needs OpenVINO: `uv sync --extra parallax`.
The file is Lite Any Stereo V2 S as ONNX, input 1x3x2944x192, largest disparity 192, made from the authors' weights with their own export script.
It is not in the repository.

`render._follow` asks `Seam.frame` for the field of every frame in order; `Template.tables` refines the lens map with it. The gains of image
fusion are worked out on the lens map as the field moves it, at its usual 200x100 points, and keep that size beside the finer map.

## The problem

The lenses are about 3 cm apart, so what is near lies at different places in their pictures at the seam: 1.7 degrees apart at 1 m, 5.7 at 30 cm.
Laid over each other it doubles; moved together by a coarse map it bends, tears, and twitches when the map changes from frame to frame.

## What the SDK does

AI stitch is its optical flow stitch with a network for the flow (docs/sdk/ai-stitch.md). The strips are 1080x60 (0.37 degrees a pixel) and
the result goes into a lens map of 200x100 points, 1.8 degrees apart. An edge between near and far is much sharper than that map can hold.

## What this does

1. Both lenses are drawn as strips round the seam, 2880x200, 0.125 degrees a pixel. The baseline is the lens axis, so rows of the strip are
   epipolar lines: distance is a move along the row, always to the same side.
2. The disparity of both lenses' points comes from a stereo network (`Network`).
3. It is kept only where it can be true. Untextured places that look the same (sky) get 0; disparities above 156 columns (nearer than about
   9 cm, more than the lenses have in common) are the network's answer when it is lost, and the template stitch stays there. The camera's own stick
   stays hidden. Where the picture is still, the median of up to five frames is used.
4. Every point goes to its place in a view that moves from the left lens to the right one over 16 degrees. The nearest wins; what neither lens
   sees is filled with the farther neighbour. A lens is shown only where it really sees that depth.
5. The result is a lens map and weight with eight times more points (`refine`). The stitch kernel takes the map's size as a parameter and
   needs no change.

## Options looked at

| | licence | verdict |
|---|---|---|
| [Lite Any Stereo V2](https://github.com/TomTomTommi/LiteAnyStereo), S ([paper](https://arxiv.org/abs/2606.24457), [weights](https://huggingface.co/tomtomtommi/LiteAnyStereoV2)) | code and weights MIT; trained partly on research-only data and on labels made by FoundationStereo (non-commercial) | tried, in use |
| the same, M, L, H | the same | M and L tried on clips, not better; H only for speed, 2.8 s a direction |
| S2M2, S | CC BY-NC 4.0 | tried, worse here |
| Fast-FoundationStereo | code: NVIDIA, research only; NVIDIA's own C-Fast weights: NVIDIA Open Model Agreement, commercial use allowed | C-Fast tried, not better, 32 s a frame |
| FoundationStereo | non-commercial | not run: its authors call the fast version over 10 times faster, so minutes a frame here |
| semi-global matching, own code after Hirschmueller 2008 | ours | tried, needs no model; tears near things without texture, so not kept (commit 40b2a39 has it) |
| [NeuFlow v2](https://github.com/neufieldrobotics/NeuFlow_v2) | Apache-2.0 | not tried: general flow, searches two directions where one is known |
| RAFT, SEA-RAFT, WAFT (BSD-3), RAFT-Stereo, IGEV, Fast-ACVNet, UniMatch (MIT), CREStereo (Apache-2.0) | permissive code | not tried: larger, or older than the first |

What is said of those not tried is from their pages. The project is for personal use, so quality decides and the licences are only noted.
The research weights of Fast-FoundationStereo are pickled objects, which can run code when loaded; they were not opened.

## A message from the driver

Intel's driver writes `kernel.errors.txt` into the current folder when OpenVINO compiles the network. On a made-up pair of strips the GPU and
the CPU agreed to 0.12 columns at most, 0.02 on average, so it can be ignored. Our own kernels do not cause it.

## Numbers

36 consecutive frames of five clips, strips at output resolution. The SDK's template, optical flow and dynamic stitch are our exact versions,
AI is the SDK itself. "Doubled": how much of the lenses' disagreement shows, brightness, 3 degrees either side of the seam (lower is better;
a hard cut also lowers it, so it was read together with the pictures).

| doubled | template | optical flow | dynamic | SDK AI | parallax | semi-global |
|---|---|---|---|---|---|---|
| X5, motorbike | 9.08 | 6.60 | 7.16 | 6.95 | **4.10** | 7.43 |
| X4 with lens guards, people | 11.88 | 8.26 | 9.35 | 7.47 | 7.03 | |
| X6, hands, face | 2.78 | 2.24 | 2.41 | 2.22 | 2.11 | 2.16 |
| Air 2 | 2.60 | 2.08 | 2.11 | 2.04 | 2.14 | |
| X5, indoors | 6.46 | 6.43 | 6.27 | 8.42 | 6.44 | |

- Clearly better only where something is 9 to 50 cm away. On X4 all the methods that move the seam look alike; on Air 2 the SDK's are level or a
  little better; on X5 indoors the network finds nothing and the template stitch is what is left.
- "Foreign", patches unlike anything in either lens (above 12 levels): worse than the SDK's AI on the motorbike, 4.7% against 2.7%. Those are the
  jagged edges and smears.
- Twitching: places where neither lens changed but the result did, by more than 8 levels: at most 0.022% of them (X6, template 0.000%).
- These runs used disparities stored from the same network with colour input; `Network` gives it grey, which scored 3.83 against 3.68 on the motorbike, both before the rule for too near things.
- Bending, on made-up straight rods with true geometry (largest distance from a straight line, degrees, before the rule for too near things):

| rod, angle to the baseline | 30 cm, 60 | 50 cm, 60 | 1 m, 60 | 2 m, 60 |
|---|---|---|---|---|
| template | 2.00 | 1.83 | 1.05 | 0.46 |
| parallax | 0.70 | 0.45 | 0.29 | 0.15 |

- Is the map or the flow the limit? Both. Motorbike, same disparities: 5.42 in the SDK's 200x100 map, 4.33 with 4 times the points, 4.10 with 8.
  X4, without its lens guards: 7.21 and 6.55 (8 times).
- Time of whole exports at 5760x2880, X4, defaults, Iris Xe, other work on the machine (load 8 to 16 on 8 threads), measured twice as the
  difference between 35 frames and 5: 1.3 and 1.9 s a frame, against 0.54 and 0.74 with optical flow. So 1000 frames take about 22 to 32 minutes
  instead of 9 to 12. The network alone, both directions: 0.64 s. An idle machine was not to be had.

## Other networks in the same place

Same clips, 36 frames, everything round the network unchanged. S ran in 16 bits as `Network` does, L and S2M2 in 32.

| doubled / still places that change by more than 8 | S (in use) | L | S2M2 S |
|---|---|---|---|
| X5, motorbike | 4.10 / 0.001% | 4.18 / 0.001% | 4.34 / 0.001% |
| X4 with lens guards | 7.03 / 0 | 6.79 / 0 | 10.94 / 0.046% |
| X6 | 2.11 / 0.022% | 2.20 / 0.014% | 2.32 / 0.143% |
| X5, indoors | 6.44 / 0.003% | 5.16 / 1.210% | 1.93 / 4.906% |
| both directions, s a frame, busy machine | 0.6 | 2.6 | 10 |

- None is better. The low numbers indoors are false: L and S2M2 match the rims of the two lenses with each other and draw a line along the seam,
  which flickers. S gives up there and the template stitch stays.
- S2M2 is lost on the whole X4 strip. One frame, points on which both directions agree: 0% as it is, 0% with the rims hidden, 25% at best in
  shorter pieces; S has 62% over the clip.
- Fast-FoundationStereo, NVIDIA's C-Fast, over the first 5 frames, against S over the same ones: motorbike 3.00 against 3.99, and the mirror arm is
  whole; X4 7.66 against 7.45, with 7.2% of patches like neither lens against 3.2%, a shoe drawn twice; X5 indoors 7.00 against 6.60, with 6.7%
  of still places changing. 32 s a frame for both directions. No clear gain, so it was not taken to the other clips and the known truth.
- M scored 3.21 on the motorbike and 6.68 on X4, but breaks the mirror arm in pieces.
- Known truth says something else. Error in columns, and points wrong by more than one, whole pictures (cuts 192 wide):

| | S | M | L | S2M2 S |
|---|---|---|---|---|
| Middlebury, quarter size | 1.00, 16.8% (1.20) | 0.70, 12.3% (0.80) | 0.78, 12.7% (0.88) | 0.44, 5.3% (0.49) |
| ETH3D | 0.34, 3.6% (0.40) | 0.27, 2.7% (0.32) | 0.24, 2.0% (0.31) | 0.19, 1.0% (0.27) |

  So width alone is not what limits a network; the lens rims, the near things and the strip's length are what those pictures do not have.
- Without the rule for too near things S2M2 joins the mirror arm, but tears the hand on X6: 4.4% of still places change.
- In 16 bits, OpenVINO's default on the GPU, S2M2 returns 0 everywhere with full confidence. S loses little (3 to 5% of points move by more than a
  column), L 9 to 38%.

## On the user's own X4 clips

Seven frames of seven clips with lens guards were looked at against optical flow, with everything else at its default. Mostly the two look the same. A hand
that optical flow draws with a dark line through it is clean, but only because the template stitch is kept there ([where the line comes from](auto-stitch.md)); a phone gets a torn edge; the
thin post of a bridge, whole but bent with optical flow, is broken. So there is no reason to choose it for such clips in general.

## Limits

- Nearer than about 9 cm it is the template stitch. A thing that crosses that distance is cut there: a mirror arm ends in the air.
- Edges of near things are jagged by a few pixels, and what is behind them can smear.
- The network has no notion of being wrong. Outside the rules of step 3 a wrong distance shows as a tear, which is worse than a double image.
