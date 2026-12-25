# FlowState stabilisation

Part of [what the SDK does](README.md); step numbers are those of the overview.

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
