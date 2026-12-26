# Photos (.insp)

An `.insp` file is a JPEG with both lenses side by side, left lens first, followed by the same trailer of metadata as a clip has
(sometimes without its index at the end; `meta.records` then walks the records backwards). Status: **exact**, see the end.

## How the SDK takes it

MediaSDKTest sends inputs that end in a picture's extension to `ins::ImageStitcherImp` and needs an `-output` path.
It passes on fewer options than for clips: FlowState, denoise, stitch fusion, accessory type, colour plus, cooling shell and the
colour sliders. **Direction lock is not among them**: with `-enable_directionlock` the output file is the same, byte for byte.
FlowState is on unless `-disable_flowstate` is given.

| Step | SDK code | Ours |
|---|---|---|
| 1. Read the file, decode the JPEG to RGBA | `ProcessSample` 0x4fbf4a0 -> `ImageUtils::DecodeToFrame` 0x618b930 -> stb_image 0x6186f80 | `jpeg.decode` |
| 2. Lens maps, FlowState, seam weights, optical flow | `Stitch` 0x4fc0b70, as for a clip's frame | `photo.Photo.tables` |
| 3. Draw from one RGBA texture | `DynamicStitchDoubleFisheyeStitchProgram` | `kernels/photo.cl` |
| 4. Write the picture | `SaveFrame` 0x4fbd7d0 -> `cv::imwrite`, quality 100, format by the ending of the path | `Photo.save` |

1. **JPEG.** stb_image's own arithmetic: integer IDCT, chroma enlarged with its 3:1 filter, and its fixed point YCbCr to RGB, which
   is full range BT.601 as in every JPEG. ffmpeg's and libjpeg's decoders give other values, so `jpeg.py` repeats stb's.
2. **Colour.** The picture is RGB already: no colour matrix, no range conversion. The shader adds 1e-7 to red as it does for clips.
3. **Size.** The offset is used as written for the picture's size (5888x2944 for X4); no window crop applies to the photos here.
   The draw's box filter gets the size of the *whole* picture, and x coordinates of both lenses refer to it: `x/2` and `x/2 + 1/2`.
4. **FlowState.** One moment for all rows: `first_frame_timestamp` in microseconds divided by 1e6. No rolling shutter: every row
   and both lenses use the same orientation. The heading is that of the photo, so in practice this levels the horizon.

## Optical flow in photos

`resetOptFlowForStitchImage` (0x61b4900) changes four settings of `FDSFlow` before the first run:

- a full search in every run, not one in several;
- no median over earlier frames;
- **variational refinement** after each level (`bcv::flow::VariationalRefinement::calcUV`, 0x694d170);
- the hint for each level is the output of the pass before, shrunk to the level.

The refinement is OpenCV's (Brox et al.): 5 fixed point iterations of 5 red-black SOR steps, omega 1.6, alpha 20, delta 5, gamma 10,
zeta 0.1, epsilon 0.001. It warps with positions rounded to 1/32 pixel, as OpenCV 4.5 did. The `cv2` of today does not
round, and differs in nearly every value (up to 0.56 pixel), so `refine.py` has a copy of the older arithmetic.

## Denoise and cooling shell in photos

**Denoise is not rebuilt.** For a photo `-enable_denoise` means neither of the filters for [clips](denoise.md): before the stitch, the whole JPEG
goes through a neural network (`ins::DenoiseProcessor::ProcessImageNoise` 0x4fa7590, `fcp::ImageDenoiser::Denoise` 0x52dfbc0,
`bva::denoiser::JpgDenoiserContext`) and then `bcv::isp::JpgDenoisePostProcess` (0x5d410b0), which also raises local contrast. The network is
`models/alo9zXMdqW2MzZXCCNmNm.ins` (the SDK's log names it), 2,165,326 bytes, 7.39 bits of entropy per byte, encrypted like the SDK's other `.ins` files.
We did not decrypt it, nor take the network from memory; `insv` refuses the option for photos. On photo 005 it changes 383,092 of 524,288 pixels at 1024x512.

The [cooling shell](cooling-shell.md) works as for clips, but the detector looks at the photo itself.

## Dynamic stitch and image fusion in photos

Both work as for a clip's first frame. For [image fusion](image-fusion.md) the photo is one RGBA picture:

- `StitchMapFromImageCPUData` (0x5fea040) leaves the merged lens map as it is, so positions count over the whole picture;
- `InterpRemapToBGR<1>` (0x64f7c70) reads red, green and blue directly, with a different sampler (0x6514680): each of the six products
  of the bilinear mean is rounded to 8 bits, half to even. For a clip's y, u and v only the result is cut off to a whole number.
- The gains are applied after the 1e-7 added to red.

## Several photos: HDR

Two inputs are refused. Three or more go to `ins::HDRProcessor::ProcessHDRSequence` (0x4fab5c0), which reads them with OpenCV and
merges them with `bcv::HDR::run` before the same stitch. The photos here contain no bracketed set, so this was only read, not
rebuilt: `insv` takes one photo at a time.

## What was compared

With the SDK's output, 0 differing pixels (`tests/test_photo.py`): ten photos at 1024x512, template and optical flow, FlowState on;
two photos without it; one at 2048x1024 (template) and 5888x2944 (template and optical flow); two with [colour sliders](colour-sliders.md), four sliders with optical flow and three with the template. The dynamic stitch and image fusion: photo 005 with each stitch and fusion, without FlowState, and with a lens guard, and photo 012 with both. The cooling shell: photo 005 with `-enable_coolingshell` (the SDK finds one), and a copy that says so in its metadata with each stitch, and with
fusion and a lens guard. A JPEG from `insv` is the SDK's, byte for byte. The decoded JPEG (17.3 million
pixels), the lens maps, the seam weights and the view matrix of photo 003 are equal bit for bit, and so are 12 calls of the refinement.

Of the 63 `.insp` files, 38 in `DCIM/Camera01` are photos. The 25 in `MISC` are 459360 byte thumbnails that are not JPEG files;
`insv` says so.
