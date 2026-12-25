# What the SDK does, step by step

MediaSDK 3.2.0 (linux64), read in IDA and confirmed by running it under gdb and a GL recorder.
Scope so far: **template stitch, FlowState off, 200x100 lookup maps**. Sections marked *open* are not analysed yet.

Status: **exact** = every value equal to the SDK's; checked on X4, X4 Air (2 clips), X5 (2 clips) and X6; **±1** = 8-bit result with the stated number of pixels off by one.

| # | Step | SDK code | Ours | Status |
|---|------|----------|------|--------|
| 1 | Read clip metadata, pick the lens offset (V6 if present) | `ins_video_metadata.cc` | – | open |
| 2 | Decode both tracks | `FFmpegDecoderImpl` (software HEVC in our runs) | – | open |
| 3 | Parse offset string | `Insta360Lens::OffsetParser::Parse` | `lens.parse` | exact (through step 4) |
| 4 | Lens map: equirect grid to lens texture coordinates | `CalFlowstateMap` -> `FlowstateRender2::FlowMapCpu` -> `OmniProjection<RadtanDistortPro>::Project` | `lens.lens_map` | exact |
| 5 | Seam weights on the sphere | `TemplateBlenderImpl::getAlpha` -> `getLeftSphereAlpha` | `alpha.seam` | exact |
| 5a | Seam rotation (IMU to body) from the offset | `getRotationFromIMUToBody` | `alpha.rotation` | exact |
| 6 | Fisheye masks, one table per camera | `calcFisheyeMaskv` -> `...C9` (X6), `...B2` (X4 Air), `...ONEX5`, `...ONEX4` | `mask.masks` | exact |
| 7 | Refine the weights with the masks, straighten the bottom rows | `getAlphaIndex`, `RefineAlphaWithFishmask` | `alpha.index_map`, `alpha.refine` | exact |
| 8 | Merge both lens maps into one texture | `arvrender::MergeUVMap` | `lens.merge` | exact |
| 9 | Draw: box filter, blend, YUV to RGB | GL program `DynamicStitchDoubleFisheye2TextureStitchProgram_YUV` | `kernels/stitch.cl` | ±1 on 1–5 of 524,288 px, given the SDK's inputs |
| 10 | Colour matrix, box size, mesh size | – | – | open |
| 11 | FlowState, direction lock | `GyroStabilizer`, step 4 with time slices | – | open |
| 12 | Optical flow, dynamic and AI stitch, stitch fusion | `SeamlessBlenderImpl`, `DISOpticalFlowImpl` | – | open |
| 13 | Colour plus, denoise, defringe, deflicker, exposure ... definition | – | – | open |
| 14 | RGB to YUV and encoding for video export | – | – | open |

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

## 9. Draw call

See `kernels/stitch.cl`. Points that matter for exactness: vertices snap to 1/256 px and texture coordinates are linear between the
snapped vertices; the shader's `acos`/`atan` are Mesa's polynomials; the render target truncates its input to a
float with fewer bits (2^-15 steps in [0.5,1), halving per octave down to 2^-18) before rounding half up. The
last point is specific to this Intel GPU, so the reference is this SDK on this machine.
