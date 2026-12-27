# Flat views

Part of [what the SDK does](README.md); step 15 of the overview. MediaSDKTest only writes whole spheres. The library also holds the viewer of Insta360's apps, which shows a
clip through a camera inside the sphere. `instant --view` uses its projections; there is no picture of the SDK's to compare with, so the checks at the end are of another kind.

## The camera

`arvrender::BaseCameraController` keeps yaw, pitch, roll, field of view, distance and aspect; `ApplyToCamera` (0x5314b90) hands them to an `Oryol::PerspectiveCamera`.

- Rotation (`GetCameraRotation`, 0x53146f0): yaw about the vertical, then pitch, then roll, as quaternions. The SDK's yaw turns to the left; ours to the right.
- The camera stands `distance` radii behind the sphere's centre, along its own axis, and looks through it. From 0 (in the centre) to 1.8.
- The field of view is from top to bottom, seen from the camera. From the centre the same edge is at `asin(sin(fov/2) * distance) + fov/2` (`CameraFovToCenterFovInRad`).

`SphereViewMode` has four presets:

| | field of view | distance | pitch | ours |
|---|---|---|---|---|
| Perspective (1) | 90° | 0 | 0 | `perspective` |
| Fisheye (0) | 75° | 0.6 | 0 | `fisheye` |
| Asteroid (2) | 137° | 1 | -90° | `small-world` |
| MagicBall (3) | 75° | 1.8 | 0 | `magic-ball` |

The apps keep the field of view between 50° and 140° (150° for the asteroid). We allow 1° to 179°.

## Projection

`HybridProjectionParam::Build` (0x533f800) fills the uniforms of the vertex shader's `HybridProject`:

- **Type 1**, perspective: projection · inverse camera matrix. All four presets are this one; only distance and angle make them different.
- **Type 4**, Panini: the camera turns in the centre, and a direction with longitude `a` and latitude `b` lands at `s sin a`, `s tan b`, with `s = (d + 1) / (d + cos a)` and `d` the
  distance. Vertical lines stay straight. The scale makes the edge at mid-height agree with the perspective picture of the same angle. The picture's sides are first rounded to a multiple of 8
  (the larger) and an even number (the other).
- Nearer than 0.0125, or where `IsValidCameraYFovInPanini` (0x5340310) says no (more than 179° across, 135° upwards, or beyond the horizon for `d >= 1`), type 4 becomes type 1.
- A transition between the two mixes the projected points. Not rebuilt: it is for the animation between the apps' modes. The SDK has no preset for Panini; ours starts at distance 1 and 90°.

## Pixels

The viewer samples **straight from the lenses**, not from a stitched panorama (`DynamicStitchDoubleFisheye2TextureRenderProgram`; `UpdateParams`, 0x53a7cd0). Its vertex shader looks the lens maps up at
the corners of a sphere of 100 x 50 quads (`BuildSphere`, 0x533c8b0); the fragment shader reads both lenses, blends with the seam weights and applies the colour matrix as the stitch does.
Of the sphere only the inner side is drawn, so a camera outside sees the far half. Beside the sphere it is black.

The box filter is not the panorama's: `SphericalRenderObject::GetFilteringBoxSize` (0x53ed700) takes lens height x angle upwards from the centre / (half the picture's height x what the lens sees),
or the same across when the camera lies on its side. Up to 1.1 it is one bilinear sample; the panorama has 2 there.

We go the other way round, from each pixel to its direction (`kernels/view.cl`) and from there through the lens maps like the stitch. Two consequences:

- The lens maps are looked up for every pixel, not at the corners of 3.6° quads. That is what the panorama does too, and it is closer to the true lens. The difference is below.
- The panorama's arc functions are the graphics driver's rough ones, which we copy to match the SDK. The viewer's shader has none, so views use exact ones.

FlowState, direction lock, accessories and both stitches work as for the panorama. The colour sliders act on the finished view; `definition` depends on the picture's size, as it does there.

## Movement

`Oryol::Animator` holds keyframes of field of view, distance, pitch and yaw, each a straight line to the next with an interpolator for time. `CameraController::SetViewMode` uses
`AccelerateDecelerateInterpolator` (0x53352b0), `(cos((t + 1) pi) + 1) / 2`, for the second it takes from one mode to the next. Our keyframes use this one between every two, so the camera comes to rest at each;
before the first and after the last it stands still. Roll is ours. Angles are not wrapped: from 170 to 190 is a short turn, from 170 to -170 a long one.

## Compared

What could be: the SDK's functions, called in its library by `tests/sdkview.py`, and its shaders, run by `tests/glview.py` with its sphere and its uniforms on our lens maps and a frame of the X4 clip (`tests/test_view.py`).

- `Build`: 600 random views of seven sizes. Panini matrices and scales equal to 1e-6; perspective ones, applied to 50 points each, to 2e-5. `IsValidCameraYFovInPanini`: the same answer 4000 times of 4000.
- The four presets are equal; the interpolator to 3e-7 at 1001 points.
- Pixels, seven views at 1280x720: with quads 16 times finer than the SDK's, 92 to 96% are equal and the rest mostly one level off (mean 0.04 to 0.08, largest 6). So projection, sampling, box and blending are the SDK's.
- With the SDK's own 100 x 50 quads: mean difference 1.9 to 6.6 levels, largest 51 to 190, at sharp edges, which its coarse sphere shifts. **Our views do not copy this**.

What could not: a whole frame from the viewer itself, since no program that comes with the SDK opens it. The box size is read from the code only (`GetFilteringBoxSize` needs the live scene), and so is how the camera's roll enters it.
The code also takes the stabilisation's rotation into account there; we use the camera's.
