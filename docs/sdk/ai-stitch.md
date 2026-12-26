# AI stitch

Part of [what the SDK does](README.md); step 12c of the overview. **Not rebuilt**: its flow comes from a neural network in a protected file.

`-stitch_type aistitch` is `SeamlessBlenderImpl` with flow type 7. The log shows model version 1 asked for and 4 used
("create ai flow estimator with single-modelPath"), run by MNN 2.8.1 with OpenCL in low precision.

## The model file

`model_clean_video_v2_5_1_20260616.ins` in the SDK's `models` folder: 2,034,051 bytes, 7.81 bits of entropy per byte, starting with
`00 ff 5d 9c 13 bc c0 5c` like the SDK's other `.ins` files. It is encrypted: `bva::util::MNNPipeline`'s constructor (0x58a0500)
runs every model through `bva::ModelDencrypt::DecryptModel` (0x58aa7c0, AES-256). It was not decrypted, and the network was not taken
from the SDK's memory either.

## Repeatability

The SDK's result is identical from run to run: three runs of frames 0 to 2 on the X6 gave the same pixels. With the network available
the stitch could therefore be compared exactly, at least on one graphics card; low precision OpenCL may round differently on another.

## The rest of it

- Strips and maps are those of the [optical flow stitch](optical-flow.md); the mask is eroded 5x5 in place of 9x9.
- The network is loaded once, at the first frame, and runs once per frame ("ai flow frame interval value is:0"; three frames, three
  `RunSession` lines). `MNNAIFlowV2::EstimateWithMask` (0x5870fe0) resizes four pictures to the network's input size, both strips and
  a mask for each, and `CalcFlows` (0x586e2a0) reads two outputs, the flows in both directions.
- `SeamlessBlenderImpl::setAIFlow` (0x5a2bf00) and `setAIFlowMap` (0x5a3b9c0) take the flows over, limit them
  (`calcMaxFlowForAIflow`, `OpticalFlow::calcPureAIFlow`) and blend the ends (`blendFlow`). These were read, not rebuilt.
- [Image fusion](image-fusion.md) runs after it in the same way as with the other stitches.
