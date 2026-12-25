# The draw call

Part of [what the SDK does](README.md); step numbers are those of the overview.

## 9. Draw call

See `kernels/stitch.cl`. The panorama is a grid of 100x50 quads (X6) or 200x100 (the others), two triangles each. What matters for exactness:

- A vertex is a float32 pixel position cut off towards 0, then snapped to 1/256 px, halves to even.
- A pixel's weight inside a triangle is float(distance) * slope, counted from a different corner in each of the two triangles, so
  neighbours can differ in the last bit. The slope along x is not 1/width: the rasteriser takes the quad's area, cut off to a
  float32, its reciprocal with 28 bits, and multiplies with the height, rounded to a float32 (`mesh.slopes`). For ten areas the
  reciprocal comes out one step off; they are listed in `mesh.OFF`.
  `tests/test_mesh.py` draws the same mesh through GL and compares every pixel's coordinate: 0 differences for 19 sizes from
  512x256 to 7680x3840 and both meshes. With 1/width, as this was done first, 1024x512 and 5760x2880 came out right with the larger
  mesh, but not 3840x1920, 5888x2944, 7680x3840, or 5760x2880 with the smaller one.
- `acos` and `atan` in the shader are Mesa's polynomials, not correctly rounded functions.
- The render target truncates its input to a float with fewer bits (2^-15 steps in [0.5,1), halving per octave down
  to 2^-18) before rounding half up.

These are properties of this GPU and driver (Intel Iris Xe, Mesa 26.1), so the reference is this SDK on this machine.
The framebuffer is stored bottom row first; the exported PNG is the same image flipped, with no further processing.
