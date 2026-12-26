/* Our own deflicker, not the SDK's: multiplies the RGB of one lens's decoded picture with gains, before the stitch. One kernel for each
 * plane; the first image is the plane itself, whose size and format the result has. Only the difference is added, so a gain of 1 changes nothing.
 * TOP: the largest code; UNIT: what an image reads as 1; LOW, YS, CS: black, and the spans of brightness and colour, in codes */
constant sampler_t SMOOTH = CLK_NORMALIZED_COORDS_TRUE | CLK_ADDRESS_CLAMP_TO_EDGE | CLK_FILTER_LINEAR;
constant sampler_t TEXEL = CLK_NORMALIZED_COORDS_FALSE | CLK_ADDRESS_CLAMP_TO_EDGE | CLK_FILTER_NEAREST;

/* gains: float, for each lens three planes (R, G, B) one below the other */
float3 gain_at(read_only image2d_t gains, float2 at) {
  int2 s = (int2)(get_image_width(gains), get_image_height(gains) / 6);
  float2 p = at * convert_float2(s - 1), i = min(floor(p), convert_float2(s - 2)), f = p - i;
  float g[3];
  for (int c = 0; c < 3; c++) {
    int2 o = convert_int2(i) + (int2)(0, (3 * LENS + c) * s.y);
    g[c] = mix(mix(read_imagef(gains, TEXEL, o).x, read_imagef(gains, TEXEL, o + (int2)(1, 0)).x, f.x),
               mix(read_imagef(gains, TEXEL, o + (int2)(0, 1)).x, read_imagef(gains, TEXEL, o + (int2)(1, 1)).x, f.x), f.y);
  }
  return (float3)(g[0], g[1], g[2]);
}

/* What the gains add to R, G and B at a point. Fades out next to white, where the camera's curve is flat and clipped light cannot come back. */
float3 change(read_only image2d_t y, read_only image2d_t u, read_only image2d_t v, read_only image2d_t gains, float2 at) {
  float l = (read_imagef(y, SMOOTH, at).x * UNIT - LOW) / YS, b = (read_imagef(u, SMOOTH, at).x * UNIT - MIDDLE) / CS, r = (read_imagef(v, SMOOTH, at).x * UNIT - MIDDLE) / CS;
  float3 c = clamp((float3)(l + 1.5748f * r, l - .1873f * b - .4681f * r, l + 1.8556f * b), 0.0f, 1.0f);
  return c * (gain_at(gains, at) - 1.0f) * (1.0f - smoothstep(.9f, 1.0f, fmax(c.x, fmax(c.y, c.z))));
}
float luma(float3 c) { return .2126f * c.x + .7152f * c.y + .0722f * c.z; }
void put(write_only image2d_t dst, int2 p, read_only image2d_t plane, float add) {
  write_imagef(dst, p, (float4)(clamp(rint(read_imagef(plane, TEXEL, p).x * UNIT + add), 0.0f, TOP) / UNIT, 0, 0, 1));
}
#define AT int2 p = (int2)(get_global_id(0), get_global_id(1)); float2 at = (convert_float2(p) + .5f) / convert_float2(get_image_dim(dst))

kernel void flicker_y(write_only image2d_t dst, unsigned int frame, read_only image2d_t y, read_only image2d_t u, read_only image2d_t v, read_only image2d_t gains) {
  AT; put(dst, p, y, YS * luma(change(y, u, v, gains, at)));
}
kernel void flicker_u(write_only image2d_t dst, unsigned int frame, read_only image2d_t u, read_only image2d_t y, read_only image2d_t v, read_only image2d_t gains) {
  AT; float3 d = change(y, u, v, gains, at); put(dst, p, u, CS * (d.z - luma(d)) / 1.8556f);
}
kernel void flicker_v(write_only image2d_t dst, unsigned int frame, read_only image2d_t v, read_only image2d_t y, read_only image2d_t u, read_only image2d_t gains) {
  AT; float3 d = change(y, u, v, gains, at); put(dst, p, v, CS * (d.x - luma(d)) / 1.5748f);
}
