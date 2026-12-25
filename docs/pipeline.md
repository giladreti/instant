# What the SDK does, step by step

MediaSDK 3.2.0 (linux64), read in IDA and confirmed by running it under gdb and a GL recorder.
Scope so far: **template stitch with FlowState on or off, 200x100 lookup maps**. Sections marked *open* are not analysed yet.

Status: **exact** = every value equal to the SDK's; checked on X4, X4 Air (2 clips), X5 (2 clips) and X6.

Steps 1–11 chained, from the .insv file to the exported PNG through ffmpeg and OpenCL, differ in **0 pixels** on the first two
frames of each of the six clips, with FlowState and without, and on eight later frames with it (`tests/test_end_to_end.py`, 1024x512).

| # | Step | SDK code | Ours | Status |
|---|------|----------|------|--------|
| 1 | Read clip metadata, pick the lens offset, apply the window crop | `ins_video_metadata.cc`, `extra_info.proto` | `meta` | exact (offset string equal) |
| 2 | Decode both tracks; the left lens is the second track | `FFmpegDecoderImpl` (software HEVC in our runs) | ffmpeg | exact, all planes |
| 3 | Parse offset string | `Insta360Lens::OffsetParser::Parse` | `lens.parse` | exact (through step 4) |
| 4 | Lens map: equirect grid to lens texture coordinates | `CalFlowstateMap` -> `FlowstateRender2::FlowMapCpu` -> `OmniProjection<RadtanDistortPro>::Project` | `lens.lens_map` | exact |
| 5 | Seam weights on the sphere | `TemplateBlenderImpl::getAlpha` -> `getLeftSphereAlpha` | `alpha.seam` | exact |
| 5a | Seam rotation (IMU to body) from the offset | `getRotationFromIMUToBody` | `alpha.rotation` | exact |
| 6 | Fisheye masks, one table per camera | `calcFisheyeMaskv` -> `...C9` (X6), `...B2` (X4 Air), `...ONEX5`, `...ONEX4` | `mask.masks` | exact |
| 7 | Refine the weights with the masks, straighten the bottom rows | `getAlphaIndex`, `RefineAlphaWithFishmask` | `alpha.index_map`, `alpha.refine` | exact |
| 8 | Merge both lens maps into one texture | `arvrender::MergeUVMap` | `lens.merge` | exact |
| 9 | Draw: box filter, blend, YUV to RGB | GL program `DynamicStitchDoubleFisheye2TextureStitchProgram_YUV` | `mesh.axis`, `kernels/stitch.cl` | exact given the SDK's textures: 0 differing pixels at 1024x512, 1920x960 and 5760x2880, FlowState on and off |
| 10 | Colour matrix, box size, mesh size | `GetColorConvertMatrixOfYUV2RGB`, `RenderModelCreator` | `color`, `render.template` | exact for BT.709, 8 and 10 bit |
| 11a | Gyro samples to orientations | `GyroProcessImpl::inputGyroDataBatchWithBoxGravityFilter` | `gyro.orientation` | exact |
| 11b | Gyro time of every frame and lens | `FixedExposureRawData`, `GyroTimeConverter::StaticAddDeltaTime` | `gyro.frame_times` | exact |
| 11c | View direction of a frame: mean of the two lenses' orientations | `averageQuaternions` | `gyro.average` | exact |
| 11d | Lens maps with rolling shutter correction | `MultiFlowstateSystem::getEquirectangleFlowMap`, `FlowMapCpu` | `flowstate.lens_map` | exact |
| 11e | The draw call's view matrix | `DynamicStitchDoubleFisheyeStitchObject::UpdateParams` | `flowstate.rotation` | exact |
| 11f | Direction lock, other stabilisation modes and gyro types | – | – | open |
| 12 | Optical flow stitch, the SDK's default (`-stitch_type optflow`) | `SeamlessBlenderImpl::getOpFisheye2SphereMap`, `bcv::flow::FDSFlow` | `optflow`, `fdsflow` | exact |
| 12a | Dynamic and AI stitch, stitch fusion | – | – | open |
| 13 | Colour plus, denoise, defringe, deflicker, exposure ... definition | – | – | open |
| 14 | Video export: the picture through YUV, RGB and YUV again, 8 bit 4:2:0 to the encoder | GL programs 36, 39, 33, 42, 45 in our captures | `kernels/export.cl`, `color.to_yuv`, `color.back` | exact up to the encoder's input |
| 14a | 10 bit export (`-enable_10bit`), the encoder's own settings | – | – | open |

## Order of calls (template mode)

Once, at the first frame: `StitcherImpl::InitCommon` -> `CreateStaticDewarpMap`; `SureInitBlender` -> `TemplateBlenderImpl::init`
-> `calcFisheyeMaskv`, `getMapAndAlpha` -> `getAlpha`.
Per frame, in `StitcherImpl::Process` -> `FlowstateAndBlenderToMap`: `CalFlowstateMap`, `GetTemplateStitchResult` ->
`RefineAlphaWithFishmask`, then `MergeUVMap`, texture upload and one draw call.

`TemplateBlenderImpl::getMap` also contains an older polynomial lens model (`ins::Dewarp::getMap`). It only runs for
offsets of version 0 and is **not** used by these clips.

## 4. Lens map

For column x and row y of a W x H grid (double precision):

    elevation = pi/2 - y * pi/(H-1)        azimuth = 2pi - x * 2pi/W
    ray = (cos el cos az, cos el sin az, sin el)
    q = Qy(pitch + 90 deg) * Qz(yaw) * Qx(roll)          (lens 0 of a pair: * Qz(180 deg))
    p = q ray;  (x, y) = p.xy / (|p| xi + p.z);  r2 = x^2 + y^2
    D = 1 + k1 r2 + k2 r2^2 + k3 r2^3 + k4 r2^4 + k5 r2^5;  a = p1 + p3 r2;  b = p2 + p4 r2
    u = x D + a (r2 + 2x^2) + 2 b x y + s1 r2 + s3 r2^2
    v = y D + b (r2 + 2y^2) + 2 a x y + s2 r2 + s4 r2^2
    pixel = (fx u + cx, fy v + cy)

f and c are first scaled by (decoded size - 1)/(calibration size - 1). The pixel is divided by (decoded size - 1) and
only then rounded to float32. A ray is outside the lens when p.z/|p| < cos(fov/2) - 0.01, with fov = 1.05 x the table
value for the lens type (210 deg for all four cameras); it gets v = -1/(n-1) and u = -1/(2n-1) in the merged texture.

The same loop does rolling shutter correction: it reads one of 51 quaternions per frame from the row the ray lands on and
repeats, at most 4 times, until the point moves less than 4 px. With FlowState off the result does not change.

## 5. Seam weights

The seam plane comes from the offset string: both lens rotations are inverted, the mean optical axis check passes when the
axes are within 0.8 degrees of opposite, and the first lens's own image axes then define the frame (float32 matrices,
closed form 3x3 inverse in double). Lenses further out of line take another path, not implemented yet.

All float32, using glibc's `sinf/cosf/acosf/atan2f`; the division by pi is done in double. The weight falls linearly
from 1 to 0 across a band around the great circle between the lenses. The band's half width depends on z: on X6 it is
3 degrees down to z = -0.906, grows to 7.5 at z = -0.985 and stays there; X5 is the same as X6; on X4 and X4 Air it is 3 degrees
everywhere. The first and last rows copy their neighbours.

## 6. Fisheye masks

800x800, uint8 then float32. The lens circle is drawn with `cv::circle` at the radius of 98 degrees (half of 200, minus 2); radii
come from a degree 4 polynomial per lens type (`Lens::getCoeff`, `radial.py`), scaled so that half the field of view lands
on sqrt(fx fy) * rho * D(rho), rho = sin/(cos + xi). The lower edge is trimmed to an angle from a per-camera table. Border pixels are cleared,
then `cv::distanceTransform` (L2, 5x5) / 4.1 clipped to 1 gives a soft edge about 4 pixels wide.

X5 differs: its table angles and the circle are turned into squared pixel radii by looking the ray up in the lens map itself
(`calcSquareRadiusFromFOV`), not through the polynomial, and the circle stops at the table's last angle (97 degrees).

## 7. Refinement

Each lens's weight is multiplied by its mask, sampled bilinearly at the lens map position, where that leaves any weight
at all; then the left weight is normalised by the sum. Rows below 80 % of the height are straightened: one run of zeros in
the middle, ones at both ends and straight ramps between them.

## 1, 2 and 10. Inputs of the draw call

- Offset: `offset_v6` (field 111), else v3, v2, v1. The window crop (field 27) moves each centre by half the size difference
  and replaces the lens size.
- Limited range 10 bit uses 1023/876 for luma and 1023/896 for chroma, and all colours are multiplied by 64 because the samples sit in
  the low bits of a 16 bit texture. The BT.709 matrix is the rounded 1.5748, -0.1873, -0.4681, 1.8556.
- Box size: int(source width x 2 / output width); 2 or less means a plain bilinear sample.
- Mesh: 200x100 quads for X3 to X6 when the height or twice the width of a track is above 5759, else 100x50.

## 9. Draw call

See `kernels/stitch.cl`. The panorama is a grid of 100x50 quads (X6) or 200x100 (the others), two triangles each. What matters for exactness:

- Vertices snap to 1/256 px. A pixel's weight inside a triangle is float(distance) * float(1/width), counted from a
  different corner in each of the two triangles, so neighbours can differ in the last bit (`mesh.axis`).
- `acos` and `atan` in the shader are Mesa's polynomials, not correctly rounded functions.
- The render target truncates its input to a float with fewer bits (2^-15 steps in [0.5,1), halving per octave down
  to 2^-18) before rounding half up.

These are properties of this GPU and driver (Intel Iris Xe, Mesa 26.1), so the reference is this SDK on this machine.
The framebuffer is stored bottom row first; the exported PNG is the same image flipped, with no further processing.

## 11. FlowState

Default in the SDK's sample program (type `kStill`, "box gravity" filter). All double precision up to 11e.

**11a.** Samples are 20 bytes: u64 microseconds and six u16. acc = (v - 32768)/1024 g; gyro = (v - 32768)/32768 * (2000 * (pi/180)) rad/s.
Single-sample spikes are removed, axes swapped for the camera (type 145, the only one seen), and the bias taken from still
stretches (501 samples). Mid-point integration gives orientations stamped (t0 + t1)/2 + 1 ms. Gravity is the box mean of the rotated
acceleration over 10 s, then a 2nd order 0.02 Hz Butterworth run forwards and backwards; the orientation is turned step by step so
that gravity points down. A clip shorter than the window uses one mean. The whole recording is always integrated, also for a trimmed clip.

**11b.** Frame n uses exposure record i + n, where i is the record nearest `first_frame_timestamp` (field 24). In a clip trimmed by the
app, record 128 lists each frame's time in the original recording, and the frame uses the record nearest first_frame_timestamp + that time.

    t = (ts/1000 - exposure * 500 + float32(gyro_timestamp)) * 0.001       ts in us, exposure in s, gyro_timestamp (field 28) in ms

The exposure is looked up again by ts/1000 * 1000, which rounding sometimes pushes to the next record. Record 4 is the left lens
and record 12, when present (X6, X4 Air), the right one; otherwise both lenses share a time.

**11c, 11d.** Orientations are looked up by slerp at t (each lens) and at 51 times across the sensor's read-out (field 25), centred on t.
For each point of the map: ray -> mount * q(row) * conj(mean), projected as in step 4 with a field of view limit of 1.2 x the
table's. The row comes from the previous projection, starting with q(t), until the point moves less than 4 px (4 rounds at most).
The mount is the lens rotation of step 4 taken through a 3x3 matrix and back. Outside a lens u and v are -1.
The weights (steps 5 and 7) use these maps for sampling, but the masks of step 6 are made once, from the unstabilised maps.

**11e.** float32. The mean orientation goes through a product with (-g, g, g, g) and (.5, -.5, -.5, .5), where g = 0.49999997, an inverse
using `rcpps` with one Newton step, a matrix cast, a half turn whose sine is -8.7e-8, glm's 4x4 inverse and another half turn.
`rcpps` is processor specific; the values here are Intel's.

## 12. Optical flow stitch

It uses the same draw call as the template stitch. Only the lens maps near the seam change, and with them the weights.
Everything below runs once per frame on the CPU, for X4, X5, X4 Air and X6 (camera codes 71, 113, 131, 193).

1. **Strip coordinates** (`strip_to_sphere`, once). The seam is unrolled into a strip of 1080 rows by 60 columns. The rows cover
   400 degrees (-200 to 200), so both ends overlap by 40.
2. **Strip lens maps** (`lens_strip`). The frame's lens maps are sampled at those coordinates. From the first jump of more than
   0.005 in u away from the middle column outwards, the map is set to -20.
3. **Strip pictures** (`picture_strip`). Luma is sampled at 180x3240 and averaged 3x3. 10 bit samples are scaled by 255/1023 and
   clamp at the picture's edge. The 8 bit reader writes 0 where u or v is not positive.
4. **Brightness** (`balance`, X4 Air and X6 only). Both strips are halved. For each row the mean of the middle half of the values in
   the 8 rows around it is compared, and the difference is added to the darker lens. The rectangles come from the first frame's mask.
5. **Blur**: 5x5 Gaussian, sigma 0.8, 8 bit fixed point.
6. **Mask** (`strip_mask`, `trim`). Pixels valid in both lenses, eroded 9x9; in the first and last fifth of the rows also limited to a
   usable field of view per angle (`calcPhiRadiusTableV6`). Later frames repeat only that limit, on the same buffer.
7. **Flow in both directions** (`fdsflow.Flow`). A two-level inverse search on 8x8 patches every 3 pixels, with a temporal median over
   three runs and a full search every tenth run.
   - The first frame runs it three times, later frames once.
   - Later frames compare the strips with a running average (30% new). Where fewer than a fifth of the neighbouring
     pixels moved by 10 or more, the flow becomes 2% new and 98% the last frame's (`updateFlowUsingMotionPyramid`).
   - Rows with little displacement in either direction are remembered for the next frame.
8. **Closing the ring** (`close_ring`). The rows within 1 degree of -180 and 180 are blended so both copies agree.
9. **Shifting the maps** (`shift`). For grid points inside a 16 degree wide seam, the strip position moves by `(1 - weight) * flow`
   and the lens map is read there again. The seam weights (steps 5 to 7) are then computed from the shifted maps.

State carries over from frame to frame, so a frame depends on where the run started. In image export the SDK runs only the frames
that were asked for and starts from scratch at the first one. `insv frames --start` does the same.

Two resizes in the SDK go through Intel's IPP, which interpolates as `a + (b - a) * f`; OpenCV's own form differs in the last bit.

## 14. Video export

The SDK does not encode the stitched picture directly. For every frame it draws

1. the stitch, as in step 9, to an 8 bit RGB target (10 bit for 10 bit clips);
2. luma and chroma of it at the same depth. A chroma sample is made from one pixel, the lower left of its 2x2 block, not from the mean;
3. that YUV picture back to an 8 bit RGB target, with the chroma interpolated;
4. luma and chroma again, now 8 bit. The encoder gets these as yuv420p.

Colours are BT.709; the range (full or limited) is the clip's. The 10 bit target rounds as `rt_unorm10` in `kernels/mesa.cl` says.

Differences we keep: in the one export looked at (X6), the SDK writes the last frame twice, 325 frames from 324; we write each
frame once. It encodes the sound anew, we copy it.
Its x264 (baseline profile, the clip's own bitrate) is not reproduced: the pictures are the same up to the encoder, the files are not.
