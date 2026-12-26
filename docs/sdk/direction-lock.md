# Direction lock

Part of [what the SDK does](README.md); step 11f there.

With `-enable_directionlock` the horizon stays level, as with FlowState, and the view turns with the camera: with a heading that is
averaged over three seconds and then smoothed. The name comes from the SDK; it does not hold a fixed direction. `EnableDirectionLock`
(0x4fe5430) switches FlowState on as well. `UpdateStabType` (0x4fe01e0) picks type kZDirectional, class `FootageRotation3dFilter_FIR`
(0x6345aa0), and `OptOrientWithZDirectional` (0x634e000) does the work, once, before the first frame.

**It uses every frame of the clip**, whichever are exported: 324 of them on our X6 clip when three were asked for. The direction
therefore does not depend on the first exported frame. A trimmed file is a clip of its own and gets its own directions.

Only the view matrix of the draw call changes. Lens maps, weights and masks are those of [FlowState](flowstate.md).

All in double precision until step 8.

1. For every frame the conjugate of the orientation at the left lens's gyro time (step 11b).
2. Window: `max(35, int(3 / dt))` frames, dt the mean frame time; 89 or 90 at 30 fps.
3. A constant turn R from the camera's front to the IMU (`getQuaternionToRenderCenter`, 0x6337a30): the ray of the left lens's middle
   pixel, 0.5 * size - 0.5, taken back through the lens model (`BackProject`, 0x62ba410; the distortion is undone with at most 20
   Gauss-Newton rounds until the squared error is below 1e-15, 0x62b9b60) and the lens's mount, then `ins::lookAt` (0x62c5010) with z up. Every
   orientation is multiplied by R on the right.
4. Headings (`ZDirectionalPathPlan`, 0x634ccf0). Two axes of the camera can give the heading, x and z. An axis within 30 degrees of the
   vertical (|z| >= 0.8660254037844387) is not usable. x leads if it is usable in at least 30 % of the frames, else z. Where the leading axis is not usable, the other
   one takes over with an offset, so that the heading runs on without a jump. Back on the leading axis the offset is kept and then
   worked off by 4.71238898038469 / window radians a frame. If the clip starts on the other axis, its first stretch is counted back
   from the first usable frame. The result is a rotation about the vertical only.
5. `QuaternionBoxFilter` (0x6333920): the average orientation, as in step 11c, over the window; at both ends the window shrinks and stays
   centred. A clip shorter than 4 frames is left alone.
6. `QuaternionIteratorWindowFilterNoBoundry` (0x6326a80), 300 rounds: every frame but the first and last becomes
   slerp(slerp(q[i-1], q[i], 1/3), slerp(q[i], q[i+1], 2/3), 1/2) of the round before.
7. Multiplied by conj(R); for a frame at time t a slerp between its neighbours, times R again (`getSmoothedFootageOrient`, 0x634e820).
   The code then makes the direction level and builds the orientation anew with `lookAt`; as the rotation is already about the
   vertical, that is (y, -x, w, -z) of it. Where exactly it is done this way matters in the last bit.
8. float32: the same product and inverse as the mean orientation in step 11e, a matrix D, and D * M takes the place of the mean orientation's
   matrix M (`UpdateParams`, 0x53b2180).

numpy's arccos differs from the C library's in the last bit of 9 % of the values; the slerps here use the latter.

Checked: steps 1 to 7 on all frames of X4, X5 and X6 (95, 86 and 324) with 0 differences. Whole pictures at 1024x512, 0 differing
pixels: template on six clips of the four cameras, five frames each, and optical flow on one clip of each camera, three frames. The encoder's input on X4 and X6, 4 frames.

None of the clips starts with the camera on its side or has the leading axis change over, so for steps 4 to 6 five sequences of made-up orientations
were written into the running SDK's memory: either axis leading, starting usable and not, with several changes. 0 differences.
Not checked: a direction exactly vertical in step 3, where `lookAt` nudges its up vector. `lock.py` stops with an error there.

With the [AI stitch](ai-stitch.md): what the encoder gets for the X4 clip, five frames, 0 differing values.
