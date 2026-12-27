# FlowState stabilisation

Part of [what the SDK does](README.md); step numbers are those of the overview.

## 11. FlowState

Default in the SDK's sample program (type `kStill`, "box gravity" filter). All double precision up to 11e.

**11a.** Samples are 20 bytes: u64 microseconds and six u16. acc = (v - 32768)/1024 g; gyro = (v - 32768)/32768 * (2000 * (pi/180)) rad/s.
Single-sample spikes are removed, axes swapped for the camera (type 145, the only one seen), and the bias taken from still
stretches (501 samples). Mid-point integration gives orientations stamped (t0 + t1)/2 + 1 ms. Gravity is the box mean of the rotated
acceleration over 10 s, then a 2nd order 0.02 Hz Butterworth run forwards and backwards; the orientation is turned step by step so
that gravity points down. A clip shorter than the window uses one mean. The whole recording is always integrated, also for a trimmed clip.

Special cases of the gravity step (`inputGyroDataBatchWithBoxGravityFilter`, 0x62f4d10; called with type 145, filter 10):

- **Upside down**, only for clips shorter than the window: the mean gravity is within about 1.4e-6 rad of +z, so any axis would do for the turn from -z (Eigen's
  `FromTwoVectors`, limit -0.999999999999). The axis is the last column of V in the SVD of the two directions (0x62f4140): with two Householder
  reflections, the longer direction first; exactly upside down it is x. The turn is (axis * sqrt(1 - w), sqrt(w)), w = (1 + max(d, -1)) / 2. In longer clips the
  step by step correction has its own rule: a turn about x when the cosine of half the angle is at most 1e-6.
- **Next to no weight** (thrown, falling): if the running sum of the turned acceleration is anywhere shorter than 0.01, the step by step correction is given up for the
  whole clip. All orientations get one turn: the mean of the filtered gravity goes to -z (up), side = up x ahead, top = side x up, where ahead is
  the x axis turned by the smallest turn from -z to the first gravity. If side is shorter than 1e-8, 1e-5 is added to ahead's z. With readings of exactly 0 at the first
  sample, as after a throw, this is the usual case; a fall later in the clip does not trigger it, as the sum has grown by then.

The ends of the data: a time before the first orientation gets the first one, a later time the last one. Once a time lay in the last interval, every
later one of the same lookup gets the last orientation as it is (`getMultipleQuaternions`, 0x62e7790). `PrecomputeStabilization::Trim` (0x60c94a0) passes the
track on without its very last orientation, so the one before it is held. A gap in the data is bridged as one long step. Without gyro data the SDK says "flowstate/directionlock
skipped" and renders unstabilised.

Checked by calling the filter in the library: 3000 made-up clips of 12 samples close to upside down, 2970 of them in the SVD branch; 84 longer ones, made up or changed from
the X4, X5 and X6 recordings (upside down, weightless at the start, in the middle or throughout, gravity reversed, gaps, times that jump back or stand still, 3 to 900 samples), and the lookup at both ends:
0 differences. Whole pictures of copies with changed gyro data, 1024x512, template, four to six frames each, 0 differing pixels. X4: upside down, readings of exactly upside down, weightless
throughout, ending early, starting late, a gap of 0.8 s, only 300 and 100 samples, no data. X6: weightless for the first 0.9 s, upside down, a gap of 3 s.

Ours, where the SDK gives nothing: with 2 or 3 samples MediaSDKTest writes no picture, and its filter refuses data in which no time passes. `instant` then renders unstabilised, as without data
(with 3 samples it uses the one orientation there is), and prints a note.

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
