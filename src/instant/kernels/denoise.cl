/* The picture denoiser, after instant/denoise.py. The including program defines EPS and LIMIT (for y, u, v). Pictures between the
 * passes are rgba like the first; those with floats hold the bytes of one in each pixel.
 * The SDK works on OpenGL's picture: rows count from the bottom, and those added to reach a multiple of 10 mirror the top. */
#pragma OPENCL FP_CONTRACT OFF
constant sampler_t PIX = CLK_NORMALIZED_COORDS_FALSE | CLK_ADDRESS_CLAMP_TO_EDGE | CLK_FILTER_NEAREST;
#define N 10                /* the coefficients are made at a tenth of the size */
#define BOX 49

int4 bytes(read_only image2d_t m, int2 p) { return convert_int4_rte(read_imagef(m, PIX, p) * 255.0f); }
float number(read_only image2d_t m, int2 p) { return as_float(convert_uchar4(bytes(m, p))); }
void put(write_only image2d_t m, int2 p, float v) { write_imagef(m, p, convert_float4(as_uchar4(v)) / 255.0f); }

/* The rounded quotient, whatever the device's division does */
float quotient(float a, float b) {
  float y = 1.0f / b;
  y = fma(fma(-b, y, 1.0f), y, y);
  float q = a * y;
  q = fma(fma(-b, q, a), y, q);
  return fma(fma(-b, q, a), y, q);
}

int3 yuv(read_only image2d_t rgb, int2 p) {
  int4 c = bytes(rgb, p);
  int y = (9617 * c.y + 4899 * c.x + 1868 * c.z + 8192) >> 14;
  return (int3)(y, clamp(((9246 * (c.z - y) + 8192) >> 14) + 128, 0, 255), clamp(((11686 * (c.x - y) + 8192) >> 14) + 128, 0, 255));
}

/* y, u, v at a tenth of the size */
kernel void shrink(write_only image2d_t dst, unsigned int frame, read_only image2d_t rgb) {
  int2 p = (int2)(get_global_id(0), get_global_id(1)), n = get_image_dim(rgb);
  int3 s = 0;
  for (int j = 0; j < N; j++)
    for (int i = 0; i < N; i++) {
      int2 q = p * N + (int2)(i, j);
      q = select(q, 2 * n - 1 - q, q >= n);
      s += yuv(rgb, (int2)(q.x, n.y - 1 - q.y));
    }
  write_imagef(dst, p, (float4)(rint(convert_float3(s) * 0.01f), 255.0f) / 255.0f);
}

/* Reflected at the edges, without repeating the edge itself */
int2 inside(int2 q, int2 n) { return n - 1 - convert_int2(abs(n - 1 - convert_int2(abs(q)))); }

/* a (upper half) and b (lower half) for y, u and v side by side */
kernel void coefficients(write_only image2d_t dst, unsigned int frame, read_only image2d_t small) {
  int2 g = (int2)(get_global_id(0), get_global_id(1)), n = get_image_dim(small), p = g % n;
  int k = g.x / n.x, s = 0, ss = 0;
  for (int j = -3; j <= 3; j++)
    for (int i = -3; i <= 3; i++) {
      int4 c = bytes(small, inside(p + (int2)(i, j), n));
      int v = k == 0 ? c.x : k == 1 ? c.y : c.z;
      s += v;
      ss += v * v;
    }
  float mean = quotient(s, BOX), var = quotient(ss, BOX) - mean * mean, a = quotient(var, var + EPS[k]);
  put(dst, g, g.y < n.y ? a : mean - a * mean);
}

/* Their means over the same box; the sum has the precision of double */
kernel void smooth(write_only image2d_t dst, unsigned int frame, read_only image2d_t ab) {
  int2 g = (int2)(get_global_id(0), get_global_id(1)), n = get_image_dim(ab) / (int2)(3, 2), p = g % n;
  float s = 0, rest = 0;
  for (int j = -3; j <= 3; j++)
    for (int i = -3; i <= 3; i++) {
      float v = number(ab, inside(p + (int2)(i, j), n) + g / n * n), t = s + v, back = t - s;
      rest += (s - (t - back)) + (v - back);
      s = t;
    }
  float m = quotient(s, BOX), left = fma(-m, (float)BOX, s) + rest;
  m = m + left / BOX;
  put(dst, g, g.y < n.y ? m : clamp(rint(m), 0.0f, 255.0f));
}

/* The coefficients enlarged, and the picture filtered with them */
kernel void finish(write_only image2d_t dst, unsigned int frame, read_only image2d_t rgb, read_only image2d_t ab) {
  int2 g = (int2)(get_global_id(0), get_global_id(1)), full = get_image_dim(rgb), n = get_image_dim(ab) / (int2)(3, 2);
  int2 p = (int2)(g.x, full.y - 1 - g.y), phase = p % N;
  int2 lo = p / N - select((int2)(0), (int2)(1), phase < N / 2), hi = min(lo + 1, n - 1);
  lo = max(lo, 0);
  int2 at20 = phase * 2 + select((int2)(-N + 1), (int2)(N + 1), phase < N / 2);
  float2 f = (float2)(quotient(at20.x, 2 * N), quotient(at20.y, 2 * N));
  int2 c1 = convert_int2_rte(f * 2048.0f), c0 = convert_int2_rte((1.0f - f) * 2048.0f);
  int3 old = yuv(rgb, g), new;
  for (int k = 0; k < 3; k++) {
    int2 at = (int2)(k * n.x, 0), down = (int2)(0, n.y);
    int2 q[4] = {at + lo, at + (int2)(hi.x, lo.y), at + (int2)(lo.x, hi.y), at + hi};
    float a[4]; int b[4];
    for (int i = 0; i < 4; i++) { a[i] = number(ab, q[i]); b[i] = number(ab, q[i] + down); }
    float top = fma(a[1] - a[0], f.x, a[0]), low = fma(a[3] - a[2], f.x, a[2]), slope = fma(low - top, f.y, top);
    int t = b[0] * c0.x + b[1] * c1.x, l = b[2] * c0.x + b[3] * c1.x;
    int base = (((t >> 4) * c0.y >> 16) + ((l >> 4) * c1.y >> 16) + 2) >> 2, was = k == 0 ? old.x : k == 1 ? old.y : old.z;
    int v = clamp(convert_int_rte((float)was * slope + (float)base), 0, 255);
    if (abs(v - was) > LIMIT[k]) v = was;
    if (k == 0) new.x = v; else if (k == 1) new.y = v - 128; else new.z = v - 128;
  }
  int y = (new.x << 14) + 8192;
  int3 out = (int3)(y + 22970 * new.z, y - 11700 * new.z - 5638 * new.y, y + 29032 * new.y) >> 14;
  write_imagef(dst, g, (float4)(convert_float3(clamp(out, 0, 255)) / 255.0f, 1.0f));
}
