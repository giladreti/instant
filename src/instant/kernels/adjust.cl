/* The colour sliders, after instant/adjust.py. The including program defines TEN (10 bits, kept in the high bits of 16, and not 8),
 * TABLE (the lattice), and for definition UP and DOWN (its strength), RADIUS and BLUR (the Gaussian weights, 1 << FRACTION in
 * all). Every picture is rgba, also the grey ones between the passes, which use only the first channels.
 * What OpenCV does with fixed point or with floats that are exact here is in whole numbers. */
#pragma OPENCL FP_CONTRACT OFF
constant sampler_t PIX = CLK_NORMALIZED_COORDS_FALSE | CLK_ADDRESS_CLAMP_TO_EDGE | CLK_FILTER_NEAREST;

#if TEN
#define TOP 1023
#define CELL 7
#define FRACTION 16
#define STORED (65535.0f / 64.0f)
int grey(int3 c) { float3 f = convert_float3(c); return convert_int_rte(f.x * 0.299f + f.y * 0.587f + f.z * 0.114f); }
#else
#define TOP 255
#define CELL 5
#define FRACTION 8
#define STORED 255.0f
int grey(int3 c) { return (c.x * 9798 + c.y * 19235 + c.z * 3735 + 16384) >> 15; }
#endif

int4 pixel(read_only image2d_t im, int2 p) { return convert_int4_rte(read_imagef(im, PIX, p) * STORED); }
float4 stored(int3 c) { return (float4)(convert_float3(c) / STORED, 1.0f); }

/* s / n in whole numbers, a half to the even side (10 bit) or up (8 bit) */
int divided(int s, int n) {
  int v = (s + n / 2) / n;
  return TEN && s % n == n / 2 ? v & ~1 : v;
}

int3 lattice(int3 p) {
  constant ushort *t = TABLE + 3 * (81 * p.z + 9 * p.y + p.x);
  return (int3)(t[2], t[1], t[0]);
}

/* tetrahedral: from the corner below, along the axis with the largest rest first; blue, then green, wins a tie, which changes nothing */
int3 look_up(int3 c) {
  int3 p = c >> CELL, f = c & ((1 << CELL) - 1), one = (f.x > f.y && f.x > f.z) ? (int3)(1, 0, 0) : (f.y > f.z) ? (int3)(0, 1, 0) : (int3)(0, 0, 1);
  int3 last = (f.x <= f.y && f.x <= f.z) ? (int3)(1, 0, 0) : (f.y <= f.z) ? (int3)(0, 1, 0) : (int3)(0, 0, 1);
  if (all(one == last)) last = one.x ? (int3)(0, 1, 0) : (int3)(1, 0, 0);
  int3 two = 1 - last, mid = two - one;
  int3 a = lattice(p), b = lattice(p + one), d = lattice(p + two), e = lattice(p + 1);
  int3 s = (b - a) * (f.x * one.x + f.y * one.y + f.z * one.z) + (d - b) * (f.x * mid.x + f.y * mid.y + f.z * mid.z)
         + (e - d) * (f.x * last.x + f.y * last.y + f.z * last.z);
  return clamp(a + convert_int3_rte(convert_float3(s) / (float)(1 << CELL)), 0, TOP);
}

kernel void adjust(write_only image2d_t dst, unsigned int frame, read_only image2d_t rgb) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  write_imagef(dst, p, stored(look_up(pixel(rgb, p).xyz)));
}

#ifdef RADIUS
#define HALF_TOP (float)((1 << FRACTION) - 1)      /* between the two blurs a value takes two channels, all their bits */
/* An eighth of the size: the mean of the four pixels in the middle of each 8x8 */
kernel void shrink(write_only image2d_t dst, unsigned int frame, read_only image2d_t rgb) {
  int2 p = (int2)(get_global_id(0), get_global_id(1)), q = 8 * p + 3;
  int s = grey(pixel(rgb, q).xyz) + grey(pixel(rgb, q + (int2)(1, 0)).xyz) + grey(pixel(rgb, q + (int2)(0, 1)).xyz) + grey(pixel(rgb, q + 1).xyz);
  write_imagef(dst, p, stored(divided(s, 4)));
}

int mirror(int i, int n) { i = abs(i); return i < n ? i : 2 * (n - 1) - i; }

kernel void blur_across(write_only image2d_t dst, unsigned int frame, read_only image2d_t small) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  uint s = 0;
  for (int i = -RADIUS; i <= RADIUS; i++) s += BLUR[i + RADIUS] * (uint)pixel(small, (int2)(mirror(p.x + i, get_global_size(0)), p.y)).x;
  write_imagef(dst, p, (float4)((float)(s >> FRACTION), (float)(s & ((1 << FRACTION) - 1)), 0.0f, 0.0f) / HALF_TOP);
}

kernel void blur_down(write_only image2d_t dst, unsigned int frame, read_only image2d_t across) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  ulong s = 1ul << (2 * FRACTION - 1);
  for (int i = -RADIUS; i <= RADIUS; i++) {
    uint4 v = convert_uint4_rte(read_imagef(across, PIX, (int2)(p.x, mirror(p.y + i, get_global_size(1)))) * HALF_TOP);
    s += (ulong)BLUR[i + RADIUS] * ((v.x << FRACTION) + v.y);
  }
  write_imagef(dst, p, stored((int)(s >> (2 * FRACTION))));
}

/* The grey picture made small and blurred, at a pixel of the full size: cv::resize, bilinear, for 8 bit with weights of 2048 */
int smooth(read_only image2d_t im, int2 p) {
  int2 t = 2 * p - 7, i = t >> 4, w = t & 15, n = get_image_dim(im);        /* (p + 1/2) / 8 - 1/2, in sixteenths */
  int4 x = clamp((int4)(i.x, i.x + 1, i.x, i.x + 1), 0, n.x - 1), y = clamp((int4)(i.y, i.y, i.y + 1, i.y + 1), 0, n.y - 1);
  int a = pixel(im, (int2)(x.s0, y.s0)).x * (16 - w.x) + pixel(im, (int2)(x.s1, y.s1)).x * w.x;
  int b = pixel(im, (int2)(x.s2, y.s2)).x * (16 - w.x) + pixel(im, (int2)(x.s3, y.s3)).x * w.x;
#if TEN
  return divided((16 - w.y) * a + w.y * b, 256);
#else
  return ((((16 - w.y) * 128 * (a * 8)) >> 16) + ((w.y * 128 * (b * 8)) >> 16) + 2) >> 2;
#endif
}

/* a / b as a CPU rounds it */
float quotient(float a, float b) {
  float q = a / b;
  return fma(fma(-q, b, a), native_recip(b), q);
}

/* What definition multiplies a pixel of grey y by, where the smooth picture has s */
float gain(int y, int s, float up, float down) {
  float g = (float)y, d = (float)(y - s);
  return quotient((d * (d >= 0.0f ? up : down) + g) + 1.0f, g + 1.0f);
}

kernel void adjust_definition(write_only image2d_t dst, unsigned int frame, read_only image2d_t rgb, read_only image2d_t blurred) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  int3 c = pixel(rgb, p).xyz;
  float3 v = convert_float3(look_up(c)) * gain(grey(c), smooth(blurred, p), UP, DOWN);
  write_imagef(dst, p, stored(clamp(convert_int3_rte(fmin(v, (float3)(TOP))), 0, TOP)));
}
#endif
