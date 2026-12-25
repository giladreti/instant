# The draw call

Part of [what the SDK does](README.md); step numbers are those of the overview.

## 9. Draw call

See `kernels/stitch.cl`. The panorama is a grid of 100x50 quads (X6) or 200x100 (the others), two triangles each. What matters for exactness:

- Vertices snap to 1/256 px. A pixel's weight inside a triangle is float(distance) * float(1/width), counted from a
  different corner in each of the two triangles, so neighbours can differ in the last bit (`mesh.axis`).
- `acos` and `atan` in the shader are Mesa's polynomials, not correctly rounded functions.
- The render target truncates its input to a float with fewer bits (2^-15 steps in [0.5,1), halving per octave down
  to 2^-18) before rounding half up.

These are properties of this GPU and driver (Intel Iris Xe, Mesa 26.1), so the reference is this SDK on this machine.
The framebuffer is stored bottom row first; the exported PNG is the same image flipped, with no further processing.
