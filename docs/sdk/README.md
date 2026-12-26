# What the SDK does, step by step

MediaSDK 3.2.0 (linux64), read in IDA and confirmed by running it under gdb and a GL recorder.
This is the overview; each feature has a file of its own. Steps marked *open* are not analysed yet.

Status: **exact** = every value equal to the SDK's; checked on X4, X4 Air (2 clips), X5 (2 clips) and X6.

Steps 1–11 chained, from the .insv file to the exported PNG through ffmpeg and OpenCL, differ in **0 pixels** on the first two
frames of each of the six clips, with FlowState and without, and on eight later frames with it (`tests/test_end_to_end.py`, 1024x512).

| # | Step | SDK code | Ours | Status |
|---|------|----------|------|--------|
| 1 | Read clip metadata, pick the lens offset, apply the window crop | `ins_video_metadata.cc`, `extra_info.proto` | `meta` | exact (offset string equal) |
| 2 | Decode both tracks; the left lens is the second track | `FFmpegDecoderImpl` (software HEVC in our runs) | ffmpeg | exact, all planes |
| 3 | Parse offset string | `Insta360Lens::OffsetParser::Parse` | `lens.parse` | exact (through step 4) |
| 3a | [Lens guards, dive cases, filters](accessories.md) | `ProtectionCaseOffset`, `OffsetConvert::convertOffset` | `accessory` | exact when the type is given; `-1`, which looks for it, only for X4 |
| 4 | Lens map: equirect grid to lens texture coordinates | `CalFlowstateMap` -> `FlowstateRender2::FlowMapCpu` -> `OmniProjection<RadtanDistortPro>::Project` | `lens.lens_map` | exact |
| 5 | Seam weights on the sphere | `TemplateBlenderImpl::getAlpha` -> `getLeftSphereAlpha` | `alpha.seam` | exact |
| 5a | Seam rotation (IMU to body) from the offset | `getRotationFromIMUToBody` | `alpha.rotation` | exact |
| 6 | Fisheye masks, one table per camera | `calcFisheyeMaskv` -> `...C9` (X6), `...B2` (X4 Air), `...ONEX5`, `...ONEX4` | `mask.masks` | exact |
| 6a | Cooling shell: detection and other edge tables (X4, X5) | `CoolingShellStateDetection` | `coolingshell`, `mask`, `optflow` | exact |
| 7 | Refine the weights with the masks, straighten the bottom rows | `getAlphaIndex`, `RefineAlphaWithFishmask` | `alpha.index_map`, `alpha.refine` | exact |
| 8 | Merge both lens maps into one texture | `arvrender::MergeUVMap` | `lens.merge` | exact |
| 9 | Draw: box filter, blend, YUV to RGB | GL program `DynamicStitchDoubleFisheye2TextureStitchProgram_YUV` | `mesh.axis`, `kernels/stitch.cl` | exact given the SDK's textures: 0 differing pixels at 1024x512, 1920x960 and 5760x2880, FlowState on and off |
| 10 | Colour matrix, box size, mesh size | `GetColorConvertMatrixOfYUV2RGB`, `RenderModelCreator` | `color`, `render.template` | exact, 8 and 10 bit |
| 10a | [Other colour spaces](colour-spaces.md) to BT.709 | `CreateTkColorSpaceWithParams`, `TkPixelConvertProgram` | `color.space`, `color.passes`, `kernels/space.cl` | exact on clips with changed tags |
| 11a | Gyro samples to orientations | `GyroProcessImpl::inputGyroDataBatchWithBoxGravityFilter` | `gyro.orientation` | exact |
| 11b | Gyro time of every frame and lens | `FixedExposureRawData`, `GyroTimeConverter::StaticAddDeltaTime` | `gyro.frame_times` | exact |
| 11c | View direction of a frame: mean of the two lenses' orientations | `averageQuaternions` | `gyro.average` | exact |
| 11d | Lens maps with rolling shutter correction | `MultiFlowstateSystem::getEquirectangleFlowMap`, `FlowMapCpu` | `flowstate.lens_map` | exact |
| 11e | The draw call's view matrix | `DynamicStitchDoubleFisheyeStitchObject::UpdateParams` | `flowstate.rotation` | exact |
| 11f | [Direction lock](direction-lock.md) | `OptOrientWithZDirectional` | `lock` | exact |
| 11g | Other stabilisation modes and gyro types | – | – | open |
| 12 | Optical flow stitch, the SDK's default (`-stitch_type optflow`) | `SeamlessBlenderImpl::getOpFisheye2SphereMap`, `bcv::flow::FDSFlow` | `optflow`, `fdsflow` | exact |
| 12a | Dynamic stitch (`-stitch_type dynamicstitch`) | `ins::DynamicSticher::Run` | `dynamic` | exact |
| 12b | Image fusion (`-enable_stitchfusion`), with any stitch | `StitchFusionImpl::Process`, `bcv::FisheyeImageFusionCpu` | `fusion` | exact |
| 12c | AI stitch (`-stitch_type aistitch`) | `bva::flow::MNNAIFlowV2`, `SeamlessBlenderImpl::setAIFlowMap` | `aistitch`, `sdknet` | exact, with the network run in the user's own SDK |
| 12d | [Photos](photos.md) (.insp): JPEG decoding, one RGB texture, refined optical flow | `ImageStitcherImp`, `VariationalRefinement::calcUV` | `photo`, `jpeg`, `refine`, `kernels/photo.cl` | exact; HDR sets open |
| 13a | Colour sliders: exposure ... definition | `bcv::ColorAdjustmentCpu` | `adjust`, `kernels/adjust.cl` | exact |
| 13b | Defringe, colour plus | neural networks in MNN | `sdkdefringe`, `colorplus`, `sdknet` | exact, with the networks run in the user's own SDK |
| 13c | Denoise: pictures by themselves, videos over seven frames ([photos](photos.md) have one of their own) | `SingleImageDenoiseCpu`, `BlockDenoise` | `denoise`, `blockdenoise`, `blockflow`, `photodenoise`, `kernels/denoise.cl`, `kernels/average.cl` | exact; for videos equal to the SDK on one core, as on several it differs from run to run |
| 13d | Deflicker | `DeflickerAlgoFilterWin`, a neural network | `deflicker` | when it acts: exact; the filter: read, not rebuilt, the model file is encrypted |
| 14 | Video export: the picture through YUV, RGB and YUV again, 4:2:0 to the encoder; 8 bits, or 10 with `-enable_10bit` | GL programs 36, 39, 33, 42, 45 in our captures | `kernels/export.cl`, `color.to_yuv`, `color.back` | exact |
| 14a | The encoders: libx264, libx265 (`-enable_h265_encoder`), `-bitrate` | `VideoExportImp::InitExporterInfo`, `FFmpegEncoder::ParseSetting` | `export.encoder` | exact: same NAL units, but for the SEI with the release's name |
| 14b | Frame count and times | `ProjectPreprocessor::GetClipTimeInfo` | `export.length` | exact |
| 14c | Sound: decoded, brought to the video's length, encoded to AAC | `ClipAudioStream`, `MixAudioStream`, FFmpeg's `aac` | `export.raw_sound`, `export.encode_sound` | exact for 48 kHz sound without an edit list; [details](sound.md) |
| 15 | [Flat views](flat-views.md): the viewer's camera, keyframes | `HybridProjectionParam::Build`, `SphereViewMode`, `Oryol::Animator` | `view`, `kernels/view.cl` | matrices equal; pixels finer than the viewer's on purpose |

## Deep dives

- [Inputs: metadata, decoding, colour matrix](inputs.md)
- [Lens guards, dive cases and filters](accessories.md)
- [Clips with other colour spaces](colour-spaces.md)
- [Lens map](lens-map.md)
- [Seam weights, fisheye masks and their refinement (template stitch)](seam-weights.md)
- [The draw call](draw.md)
- [FlowState stabilisation](flowstate.md)
- [Direction lock](direction-lock.md)
- [Optical flow stitch](optical-flow.md)
- [Dynamic stitch](dynamic-stitch.md)
- [Image fusion](image-fusion.md)
- [AI stitch](ai-stitch.md)
- [Photos](photos.md)
- [Colour sliders](colour-sliders.md)
- [Defringe and colour plus](defringe-colour-plus.md)
- [Denoise](denoise.md)
- [Deflicker](deflicker.md)
- [Cooling shell](cooling-shell.md)
- [Video export](video-export.md)
- [Sound of a video export](sound.md)
- [Flat views](flat-views.md)

## Order of calls (template mode)

Once, at the first frame: `StitcherImpl::InitCommon` -> `CreateStaticDewarpMap`; `SureInitBlender` -> `TemplateBlenderImpl::init`
-> `calcFisheyeMaskv`, `getMapAndAlpha` -> `getAlpha`.
Per frame, in `StitcherImpl::Process` -> `FlowstateAndBlenderToMap`: `CalFlowstateMap`, `GetTemplateStitchResult` ->
`RefineAlphaWithFishmask`, then `MergeUVMap`, texture upload and one draw call.

`TemplateBlenderImpl::getMap` also contains an older polynomial lens model (`ins::Dewarp::getMap`). It only runs for
offsets of version 0 and is **not** used by these clips.
