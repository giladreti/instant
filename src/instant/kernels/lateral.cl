/* Lateral colour error of a lens, taken out of its colour planes before the stitch: red and blue are read from where the lens put
 * them, along the radius. Our own, after instant/defringe.py; the SDK has nothing like it. Brightness stays as it is.
 * The including program defines W and H (of the lens picture), CX and CY (its centre), LUMA and CHROMA (stored values to 0..1),
 * and SHIFT, for red and then blue at BINS radii from 0 to W / 2, in pixels of the colour planes. */
constant sampler_t LIN = CLK_NORMALIZED_COORDS_TRUE | CLK_ADDRESS_CLAMP_TO_EDGE | CLK_FILTER_LINEAR;

/* Red and blue at a place, given in pixels of the lens picture. There a colour plane is half as wide, and so is this mean of four. */
float2 red_blue(read_only image2d_t y, read_only image2d_t u, read_only image2d_t v, float2 at) {
  float2 p = at / (float2)(W, H);
  float l = read_imagef(y, LIN, p).x * LUMA;
  return (float2)(l + 1.5748f * CHROMA * read_imagef(v, LIN, p).x, l + 1.8556f * CHROMA * read_imagef(u, LIN, p).x);
}
float shift(int colour, float r) {
  float t = clamp(r / (W / 2.0f), 0.0f, 1.0f) * (BINS - 1); int i = min((int)t, BINS - 2);
  return mix(SHIFT[colour * BINS + i], SHIFT[colour * BINS + i + 1], t - i);
}
/* What to add to the planes u and v */
float2 correction(read_only image2d_t y, read_only image2d_t u, read_only image2d_t v, int2 p) {
  float2 at = 2.0f * convert_float2(p) + 1.0f, d = at - (float2)(CX, CY);
  float r = length(d) + 1e-3f;
  float red = 2.0f * shift(0, r), blue = 2.0f * shift(1, r);
  if (red == 0.0f && blue == 0.0f) return 0.0f;
  d /= r;
  float2 is = red_blue(y, u, v, at);
  float2 more = (float2)(red_blue(y, u, v, at - red * d).x, red_blue(y, u, v, at - blue * d).y) - is;
  float light = 0.2126f * more.x + 0.0722f * more.y;
  return (float2)((more.y - light) / 1.8556f, (more.x - light) / 1.5748f) / CHROMA;
}
kernel void lateral_u(write_only image2d_t dst, unsigned int frame, read_only image2d_t u, read_only image2d_t y, read_only image2d_t v) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  write_imagef(dst, p, read_imagef(u, LIN, (convert_float2(p) + 0.5f) / (float2)(W / 2, H / 2)) + correction(y, u, v, p).x);
}
kernel void lateral_v(write_only image2d_t dst, unsigned int frame, read_only image2d_t v, read_only image2d_t y, read_only image2d_t u) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  write_imagef(dst, p, read_imagef(v, LIN, (convert_float2(p) + 0.5f) / (float2)(W / 2, H / 2)) + correction(y, u, v, p).y);
}
