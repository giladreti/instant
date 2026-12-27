/* The averaging of the video denoiser, after instant/blockdenoise.py. The including program defines DEEP (10 bits, kept in the high bits
 * of 16), FULL (full range), BLOCK and OWN. Pictures are laid out as in export.cl. All in whole numbers. */
constant sampler_t PIX = CLK_NORMALIZED_COORDS_FALSE | CLK_ADDRESS_CLAMP_TO_EDGE | CLK_FILTER_NEAREST;
#if DEEP
#define MOST 1023
#define UNIT 4
#else
#define MOST 255
#define UNIT 1
#endif
#define SPAN(c) ((c) ? 224 * UNIT : 219 * UNIT)
#define ZERO(c) ((c) ? 128 * UNIT : 0)
#define LOW(c) ((c) ? 128 * UNIT : 16 * UNIT)

/* d * to / span, rounded half away from zero */
int scaled(int d, int to, int span) { int v = (abs(d) * to + span / 2) / span; return d < 0 ? -v : v; }

/* A sample in full range; c: of the chroma */
int sample(read_only image2d_t m, int2 p, int c) {
#if DEEP
  int v = convert_int_rte(read_imagef(m, PIX, p).x * 65535.0f) >> 6;
#else
  int v = convert_int_rte(read_imagef(m, PIX, p).x * 255.0f);
#endif
  return FULL ? v : clamp(ZERO(c) + scaled(v - LOW(c), MOST, SPAN(c)), 0, MOST);
}

/* The luma at half the size in 8 bits, for the motion search */
kernel void shrink(write_only image2d_t dst, unsigned int frame, read_only image2d_t yuv) {
  int2 p = (int2)(get_global_id(0), get_global_id(1)), q = 2 * p;
  int v = sample(yuv, q, 0) + sample(yuv, q + (int2)(1, 0), 0) + sample(yuv, q + (int2)(0, 1), 0) + sample(yuv, q + 1, 0);
#if DEEP
  v = convert_int_rte(v * 0.25f);                    /* halves to even, as OpenCV does with 16 bits */
  write_imagef(dst, p, (float4)((v * 255 / 1023) / 255.0f));
#else
  write_imagef(dst, p, (float4)(((v + 2) >> 2) / 255.0f));
#endif
}

/* Four of the numbers in `cells`, each 16 bits in two bytes */
int4 numbers(read_only image2d_t cells, int x, int y) {
  int4 a = convert_int4_rte(read_imagef(cells, PIX, (int2)(2 * x, y)) * 255.0f), b = convert_int4_rte(read_imagef(cells, PIX, (int2)(2 * x + 1, y)) * 255.0f);
  return convert_int4(as_short4(convert_ushort4((int4)(a.x | a.y << 8, a.z | a.w << 8, b.x | b.y << 8, b.z | b.w << 8))));
}

/* The weight of a sample that is `d` away */
int alike(int d, int weight) {
#if DEEP
  d = 255 * (d + 1024) / 1023 - 256;
#endif
  d = abs(d);
  return weight > 64 * d ? 256 : max(3 * weight - 64 * d, 0) * 2 / max(d, 1);
}

/* yuv0 to yuv6: from three frames after to three before. cells: by block and for each other frame, the first one before all, the vector and
 * the weights of luma and chroma; then the largest change of luma and chroma, and the weight (blockdenoise.packed) */
kernel void average(write_only image2d_t dst, unsigned int frame, read_only image2d_t yuv0, read_only image2d_t yuv1, read_only image2d_t yuv2,
                    read_only image2d_t yuv3, read_only image2d_t yuv4, read_only image2d_t yuv5, read_only image2d_t yuv6, read_only image2d_t cells) {
  int2 g = (int2)(get_global_id(0), get_global_id(1)), n = get_image_dim(yuv3), corner = 0;
  n.y = n.y * 2 / 3;
  int c = g.y >= n.y;
  if (c) { n /= 2; corner = (int2)(g.x >= n.x ? n.x : 0, 2 * n.y); }
  int2 p = g - corner, blocks = get_image_dim(cells) / (int2)(2, 7), b = min(p / (BLOCK >> c), blocks - 1);
  int4 set = numbers(cells, b.x, b.y + 6 * blocks.y);
  int was = sample(yuv3, g, c), total = OWN, sum = was * OWN;
#define ADD(image, k) { \
    int4 m = numbers(cells, b.x, b.y + k * blocks.y); \
    int v = sample(image, corner + clamp(p + (m.xy >> c), (int2)(0), n - 1), c), w = min(alike(v - was, set.z), c ? m.w : m.z); \
    total += w; sum += w * v; }
  ADD(yuv6, 0) ADD(yuv5, 1) ADD(yuv4, 2) ADD(yuv2, 3) ADD(yuv1, 4) ADD(yuv0, 5)
  int most = c ? set.y : set.x, v = clamp((sum + total / 2) / total, was - most, was + most);
  if (!FULL) v = clamp(LOW(c) + scaled(v - ZERO(c), SPAN(c), MOST), 0, MOST);
#if DEEP
  write_imagef(dst, g, (float4)((v << 6) / 65535.0f));
#else
  write_imagef(dst, g, (float4)(v / 255.0f));
#endif
}
