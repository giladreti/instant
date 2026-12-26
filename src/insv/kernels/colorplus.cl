/* Colour plus around its network, after insv/colorplus.py: the picture the network sees, its colour table applied, and the local
 * contrast that follows, for which the SDK uses OpenCV on the CPU. The including program defines TEN (10 bits, kept in the high
 * bits of 16, and not 8), PAD (what is repeated of the
 * picture on each side), BOX (the side of the guided filter's box) and STRENGTH. The SDK's pictures have the bottom row first;
 * so have the small ones here, because rounding is not the same from both ends. Every picture is rgba; numbers are kept as they are,
 * colours aside, and a float takes four channels, a byte in each. */
constant sampler_t PIX = CLK_NORMALIZED_COORDS_FALSE | CLK_ADDRESS_CLAMP_TO_EDGE | CLK_FILTER_NEAREST;
constant sampler_t LIN = CLK_NORMALIZED_COORDS_TRUE | CLK_ADDRESS_CLAMP_TO_EDGE | CLK_FILTER_LINEAR;

#if TEN
#define RAW 65535.0f
#define SHIFT 6
#define TOP 1023
#define FINE 27
#define rt_unorm rt_unorm10
#else
#define RAW 255.0f
#define SHIFT 0
#define TOP 255
#define FINE 25
#define rt_unorm rt_unorm8
#endif

int4 pixel(read_only image2d_t im, int2 p) { return convert_int4_rte(read_imagef(im, PIX, p) * RAW); }
float4 stored(int4 c) { return convert_float4(c) / RAW; }
int4 colour(read_only image2d_t im, int2 p) { return pixel(im, p) >> SHIFT; }
float4 coloured(int3 c) { return stored((int4)(c << SHIFT, (int)RAW)); }
float4 bytes(float v) { uint u = as_uint(v); return stored((int4)(u & 255, u >> 8 & 255, u >> 16 & 255, u >> 24)); }
float number(read_only image2d_t im, int2 p) { uint4 c = convert_uint4(pixel(im, p)); return as_float(c.x | c.y << 8 | c.z << 16 | c.w << 24); }
/* a / b as a CPU rounds it */
float quotient(float a, float b) { float q = a / b; return fma(fma(-q, b, a), native_recip(b), q); }

/* What the network sees */
kernel void small(write_only image2d_t dst, unsigned int frame, read_only image2d_t rgb) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  float2 c = (convert_float2(p) + 0.5f) / (float2)(get_global_size(0), get_global_size(1));
  float3 v = read_imagef(rgb, LIN, c).xyz;
#if TEN
  v *= 65535.0f / 64.0f / 1023.0f;
#endif
  write_imagef(dst, p, stored((int4)(convert_int3(rt_unorm8(v)), 255)));
}

/* The colour table, 33 a side, red fastest: `table` has one number in a pixel, blue, green and red below each other. The GPU
 * gives a step between two places 256 levels, and its result about FINE bits. */
kernel void look(write_only image2d_t dst, unsigned int frame, read_only image2d_t rgb, read_only image2d_t table) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  int3 c = colour(rgb, p).xyz, t = clamp((c * (2 * 33 * 256) - (255 * TOP)) / (2 * TOP), 0, 32 * 256), i = t >> 8, w = t & 255;
  float v[3];
  for (int k = 0; k < 3; k++) {
    ulong s = 0;
    for (int n = 0; n < 8; n++) {
      int3 o = (int3)(n & 1, n >> 1 & 1, n >> 2), q = min(i + o, 32), f = select(256 - w, w, o == 1);
      s += (ulong)(f.x * f.y * f.z) * (ulong)read_imagef(table, PIX, (int2)(33 * q.z + q.y, 33 * (2 - k) + q.x)).x;
    }
    v[k] = (float)(((s << (FINE - 23)) + TOP) / (2 * TOP)) / (float)(1 << FINE);       /* s / 2^24 / TOP */
  }
  write_imagef(dst, p, coloured(convert_int3(rt_unorm((float3)(v[0], v[1], v[2])))));
}

/* Brightness of the padded picture, bottom row first */
int grey(read_only image2d_t rgb, int2 p) {
  int2 n = get_image_dim(rgb);
  int4 c = colour(rgb, (int2)((p.x - PAD + n.x) % n.x, n.y - 1 - p.y));
#if TEN
  return convert_int_rte(rint(((float)c.x * 0.299f + (float)c.y * 0.587f) + (float)c.z * 0.114f) * 0.24926686217f);
#endif
  return (c.x * 9798 + c.y * 19235 + c.z * 3735 + 16384) >> 15;
}

kernel void halve(write_only image2d_t dst, unsigned int frame, read_only image2d_t rgb) {
  int2 p = (int2)(get_global_id(0), get_global_id(1)), q = 2 * p;
  int g = grey(rgb, q) + grey(rgb, q + (int2)(1, 0)) + grey(rgb, q + (int2)(0, 1)) + grey(rgb, q + 1);
  write_imagef(dst, p, stored((int4)((g + 2) >> 2, 0, 0, 255)));
}

/* cv::resize, bilinear, from s pixels to d: the four for pixel p, and the weights of the second column and row. Beyond the
 * middle of the last column its weight is dropped; a row there is taken twice, each with its weight. */
typedef struct { int2 a, b; float2 w; } Four;
Four four(int2 p, int2 s, int2 d) {
  int2 t = (2 * p + 1) * s - d, i = select(t / (2 * d), (int2)(-1), t < 0);
  Four r = {clamp(i, 0, s - 1), clamp(i + 1, 0, s - 1), {0.0f, quotient((float)t.y, (float)(2 * d.y)) - (float)i.y}};
  if (r.a.x == i.x && r.b.x > i.x) r.w.x = quotient((float)t.x, (float)(2 * d.x)) - (float)i.x;
  return r;
}
int resized(read_only image2d_t im, int2 p, int2 n) {
  Four f = four(p, get_image_dim(im), n);
  int2 w = convert_int2_rte(f.w * 2048.0f), u = convert_int2_rte((1.0f - f.w) * 2048.0f);
  int a = pixel(im, f.a).x * u.x + pixel(im, (int2)(f.b.x, f.a.y)).x * w.x, b = pixel(im, (int2)(f.a.x, f.b.y)).x * u.x + pixel(im, f.b).x * w.x;
  return (((u.y * (a >> 4)) >> 16) + ((w.y * (b >> 4)) >> 16) + 2) >> 2;
}
float resized_float(read_only image2d_t im, int2 p, int2 n) {
  Four f = four(p, get_image_dim(im), n);
  float2 w = f.w, u = 1.0f - w;
  float a = number(im, f.a) * u.x + number(im, (int2)(f.b.x, f.a.y)) * w.x, b = number(im, (int2)(f.a.x, f.b.y)) * u.x + number(im, f.b) * w.x;
  return a * u.y + b * w.y;
}

kernel void shrink(write_only image2d_t dst, unsigned int frame, read_only image2d_t half_size) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  write_imagef(dst, p, stored((int4)(resized(half_size, p, (int2)(get_global_size(0), get_global_size(1))), 0, 0, 255)));
}

int2 mirror(int2 p, int2 n) { p = convert_int2(abs(p)); return select(2 * (n - 1) - p, p, p < n); }
/* The mean over the box from the sum of its values, which are in steps of 2^-bits */
float mean(long s, int bits) {
  ulong t = abs(s), n = BOX * BOX, q;
  if (t == 0) return 0.0f;
  int up = min((int)clz(t) - 1, 60 - bits);
  t <<= up; q = t / n;
  float v = ldexp(convert_float_rte(q | (q * n != t)), -up - bits);
  return s < 0 ? -v : v;
}

/* The guided filter with the picture as its own guide: picture = gain * picture + base, where the gain is 0 in flat places */
float2 model(read_only image2d_t im, int2 p) {
  int2 n = get_image_dim(im);
  long s = 0, s2 = 0;
  for (int y = 0; y < BOX; y++) for (int x = 0; x < BOX; x++) {
    int v = pixel(im, mirror(p + (int2)(x, y) - BOX / 2, n)).x;
    s += v; s2 += v * v;
  }
  float m = mean(s, 0), v = mean(s2, 0) - m * m, a = quotient(v, v + 3251.25f);
  return (float2)(a, m - a * m);
}
kernel void gain(write_only image2d_t dst, unsigned int frame, read_only image2d_t tiny) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  write_imagef(dst, p, bytes(model(tiny, p).x));
}
kernel void base(write_only image2d_t dst, unsigned int frame, read_only image2d_t tiny) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  write_imagef(dst, p, bytes(model(tiny, p).y));
}

float box(read_only image2d_t im, int2 p, int bits) {
  int2 n = get_image_dim(im);
  long s = 0;
  for (int y = 0; y < BOX; y++) for (int x = 0; x < BOX; x++)
    s += convert_long_rte(ldexp(number(im, mirror(p + (int2)(x, y) - BOX / 2, n)), bits));
  return mean(s, bits);
}
kernel void gain_mean(write_only image2d_t dst, unsigned int frame, read_only image2d_t im) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  write_imagef(dst, p, bytes(box(im, p, 45)));
}
kernel void base_mean(write_only image2d_t dst, unsigned int frame, read_only image2d_t im) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  write_imagef(dst, p, stored((int4)(clamp(convert_int_rte(box(im, p, 36)), 0, 255), 0, 0, 255)));
}

/* Away from the smooth picture, most in the middle tones */
kernel void contrast(write_only image2d_t dst, unsigned int frame, read_only image2d_t rgb, read_only image2d_t half_size, read_only image2d_t a, read_only image2d_t b) {
  int2 p = (int2)(get_global_id(0), get_global_id(1)), n = get_image_dim(half_size), q = (int2)(p.x + PAD, get_global_size(1) - 1 - p.y), h = q / 2;
  int3 c = colour(rgb, p).xyz;
  int g = grey(rgb, q);
  int s = clamp(convert_int_rte((float)pixel(half_size, h).x * resized_float(a, h, n) + (float)resized(b, h, n)), 0, 255);
  c = clamp(c + ((STRENGTH * min(128 - (int)abs(g - 127), 64) * (g - s)) >> 17) * (TEN ? 4 : 1), 0, TOP);
  write_imagef(dst, p, coloured(c));
}
