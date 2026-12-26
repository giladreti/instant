# Clips with other colour spaces

Part of [what the SDK does](README.md); step 10a of the overview. Every clip of ours is BT.709. The comparisons below use copies of an X4 and an X6
clip with other colour tags in the HEVC stream (`hevc_metadata`); only the tags differ, so the pictures look wrong, but the SDK takes the path for such a clip.

## Which one it is

`ins::CreateTkColorSpaceWithParams` (0x73ab5e0) sorts the stream's matrix, primaries and transfer:

| matrix | primaries, transfer | TkColorSpace | to BT.709 |
|---|---|---|---|
| bt709 | bt709, sRGB (iec61966-2-1) | 1, sRGB | converted: another curve |
| bt709 | anything else, Display P3 too | 3, BT.709 | nothing |
| bt2020nc | smpte432, smpte2084 | 8, P3 with PQ | converted |
| bt2020nc | anything else | 5, HLG | tone mapping, then converted |
| others or none | smpte432 | 4, Display P3 | converted |
| others or none | anything else | 0, none | nothing |

## YUV to RGB

The matrix follows the stream's: 1.402, -0.344, -0.714, 1.772 for BT.601 (bt470bg, smpte170m, and streams that name none), 1.4746, -0.164553, -0.571353, 1.8814
for BT.2020, and the one in [inputs](inputs.md) for BT.709. Range and depth are handled as there.

## Conversion

After the stitch and the [colour sliders](colour-sliders.md) a pass of its own (`TkPixelConvertProgram`; matrix from `ins::GetColorSpaceConvertMatrix`, 0x5f82640) makes
BT.709 of the picture: the source's curve to linear light, a 3x3 matrix between the primaries, the BT.709 curve. PQ has no curve in this shader: the values pass as if linear.
HLG goes through tone mapping first (mode 2, brightest value 1000): a curve of three pieces on the luminance, with the chroma scaled along, all in BT.2020.
`kernels/space.cl` follows the order of operations of the shader as Mesa compiles it.

## In a video export

After the stitch the picture is converted, then it goes through YUV and back ([video export](video-export.md)). What comes back is sorted by the table above **again**, with only its matrix
known, not that it is BT.709 by now. With a BT.2020 matrix it counts as HLG and gets tone mapping and conversion a second time (P3 with PQ too, the second time as HLG); in all other cases
the second pass does nothing. So a video of an HLG clip does not have the colours of its pictures. We do the same.

- The first YUV and the way back use the clip's own matrix, the YUV for the encoder that of BT.709 for BT.709 clips and that of BT.601 for all others.
- 10 bit clip, 8 bit export: the stitch and the sliders have 8 bits here, the converter gives 10, the picture back from YUV and the second conversion 8.
- 10 bit export: all have 10, but for the picture back from YUV, which has 8 if it is converted again.

Our file is tagged with the matrix used and otherwise as BT.709. How the SDK tags such files has not been looked at.

## Compared

See `tests/test_colour_space.py`; each comparison is of 1024x512 pictures, template stitch with FlowState, 0 differing pixels or bytes.

- Pictures: X4 (8 bit, full range) with tags for BT.601, bt470bg, none at all, BT.2020 with its own and with HLG's transfer, Display P3 and sRGB; X6 (10 bit, limited range) for BT.601, HLG,
  P3 with PQ, and P3 primaries with a BT.709 matrix. All six rows of the table above are among them.
- What the encoder gets, two or three frames each: X4 for BT.601, BT.2020, Display P3, and HLG with sliders; X6 for HLG, P3 with a BT.709 matrix, and P3 with PQ; X4 for BT.601 and X6 for HLG with denoise, five frames;
  HLG with sliders; the same with `-enable_10bit` for HLG, HLG with sliders and P3 with PQ.

## Lenses out of line

`alpha.rotation` turns the seam with the lenses when their axes are not opposite each other ([seam weights](seam-weights.md)). No camera of ours is off by enough, so two
clips got another offset string in their metadata (one lens turned, 1.09 degrees on X4 and 2.06 on X5): 0 differing pixels in both.
