# Video export

Part of [what the SDK does](README.md); step numbers are those of the overview.

## 14. Video export

The SDK does not encode the stitched picture directly. For every frame it draws

1. the stitch, as in step 9, to an 8 bit RGB target (10 bit for 10 bit clips). With a filter after the stitch
   ([colour sliders](colour-sliders.md), [the networks](defringe-colour-plus.md)) this has the depth of the export instead, 8 bit, and the
   last filter's 8 bit picture is copied to the 10 bit target that step 2 reads;
2. luma and chroma of it at the same depth. A chroma sample is made from one pixel, the lower left of its 2x2 block, not from the mean;
3. that YUV picture back to an 8 bit RGB target, with the chroma interpolated;
4. luma and chroma again, now 8 bit. The encoder gets these as yuv420p.

Colours are BT.709, but see [other colour spaces](colour-spaces.md); the range (full or limited) is the clip's. The 10 bit target rounds as `rt_unorm10` in `kernels/mesa.cl` says.

Differences we keep: in the one export looked at (X6), the SDK writes the last frame twice, 325 frames from 324; we write each
frame once. It encodes the sound anew, we copy it.
Its x264 (baseline profile, the clip's own bitrate) is not reproduced: the pictures are the same up to the encoder, the files are not.
