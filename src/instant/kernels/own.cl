/* The passes of stitch.cl, export.cl and average.cl for our own process (chip.py): the same numbers to the last bit, with far fewer reads. A work item makes several pixels, what is
 * the same for many comes from memory instead of pictures, and the yuv picture is two: the luma, and the chroma at half the size with u and v side by side.
 * Comes after stitch.cl and export.cl. DENOISE: with the passes of the denoiser, which want the settings of average.cl.
 * maps: as for the kernel stitch; here they become pictures with four numbers a point */
kernel void lens_points(write_only image2d_t dst, read_only image2d_t maps) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  write_imagef(dst, p, stack4(maps, p, get_global_size(1)));
}
kernel void weight_points(write_only image2d_t dst, read_only image2d_t maps) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  write_imagef(dst, p, read_imagef(maps, PIX, p + (int2)(0, 4 * get_global_size(1))));
}
/* Those of the left lens, below them the right lens's */
kernel void gain_points(write_only image2d_t dst, read_only image2d_t maps) {
  int2 p = (int2)(get_global_id(0), get_global_id(1)), at = (int2)(p.x, get_image_height(maps) - 600 + p.y % 100 + p.y / 100 * 300);
  write_imagef(dst, p, (float4)(read_imagef(maps, PIX, at).x, read_imagef(maps, PIX, at + (int2)(0, 100)).x, read_imagef(maps, PIX, at + (int2)(0, 200)).x, 1.0f));
}
/* The tables of mesh.axis: x, below it y */
kernel void mesh_points(write_only image2d_t dst, read_only image2d_t params) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  write_imagef(dst, p, stack4(params, (int2)(p.x, 4 * p.y), 1));
}

/* As `tap`, for places in 0 to 1 or less than a point beyond */
Tap tap_near(float2 c, int2 sz) {
  float2 p = c * convert_float2(sz), i = floor(p), f = p - i;
  int2 lo = convert_int2(i) - convert_int2(select((int2)(0), (int2)(1), f < 0.5f));
  float2 w = f + select((float2)(-0.5f), (float2)(0.5f), f < 0.5f);
  int x0 = lo.x < 0 ? lo.x + sz.x : lo.x >= sz.x ? lo.x - sz.x : lo.x, x1 = x0 + 1 == sz.x ? 0 : x0 + 1;
  int y0 = clamp(lo.y, 0, sz.y - 1), y1 = clamp(lo.y + 1, 0, sz.y - 1);
  Tap t = {(int2)(x0, y0), (int2)(x1, y0), (int2)(x0, y1), (int2)(x1, y1), w};
  return t;
}
float4 between(read_only image2d_t m, Tap t, int row) {
  int2 at = (int2)(0, row);
  float4 a = read_imagef(m, PIX, t.a + at), b = read_imagef(m, PIX, t.c + at);
  a = fma((float4)(t.w.x), read_imagef(m, PIX, t.b + at) - a, a);
  b = fma((float4)(t.w.x), read_imagef(m, PIX, t.d + at) - b, b);
  return fma((float4)(t.w.y), b - a, a);
}

/* n: the last row of params */
float2 mesh_near(int2 p, global const float *n, read_only image2d_t mesh) {
  float4 x = read_imagef(mesh, PIX, (int2)(p.x, 0)), y = read_imagef(mesh, PIX, (int2)(p.y, 1));
  int k = (int)((x.w - n[39]) * 768.0f) + (int)((y.w - n[40]) * 256.0f);
  float sx = n[41 + k], sy = n[50 + k];
  if ((long)(y.z * 512.0f) * (long)(x.w * 256.0f) > (long)(x.z * 512.0f) * (long)(y.w * 256.0f))
    return (float2)(fma(x.z * sx, x.y - x.x, x.x), fma((y.w - y.z) * sy, y.x - y.y, y.y));
  return (float2)(fma((x.w - x.z) * sx, x.x - x.y, x.y), fma(y.z * sy, y.y - y.x, y.x));
}

#if STITCH_TEN
#define STORE rt_unorm10
#else
#define STORE rt_unorm8
#endif
/* What the stitch stores for pixel p of a picture of this size, 0 to 255 or 1023. n: the numbers of params; g: there */
#define FROM global const float *g, read_only image2d_t mesh, read_only image2d_t points, read_only image2d_t weight, GAIN \
  read_only image2d_t ly, read_only image2d_t lu, read_only image2d_t lv, read_only image2d_t ry, read_only image2d_t ru, read_only image2d_t rv
#if FUSED
#define GAIN read_only image2d_t gain,
#define THESE g, mesh, points, weight, gain, ly, lu, lv, ry, ru, rv
#else
#define GAIN
#define THESE g, mesh, points, weight, ly, lu, lv, ry, ru, rv
#endif
float3 stitched(int2 p, int2 size, const float *n, FROM) {
  int2 msz = get_image_dim(points);
  float2 uv, bs = vload2(0, n + 33), src = vload2(0, n + 37);
  float3 one = (float3)(1.0f), fa = one, fb = one, a = (float3)(0.0f);
#if VIEW
  float3 ray;
  if (!view_ray(p, size, n + 39, &ray)) return STORE(a);
  uv = sphere_uv(ray.x, ray.y, ray.z, n);
#else
  uv = map_plane_uv(mesh_near(p, g, mesh), n);
#endif
#if FUSED
  Tap at = tap_near(uv, (int2)(200, 100));
  fa = between(gain, at, 0).xyz; fb = between(gain, at, 100).xyz;
#endif
  uv.y = fma(uv.y, (float)msz.y - 1.0f, 0.5f) * native_recip((float)msz.y);
  uv.x = fma(0.5f, native_recip((float)msz.x), uv.x);
  Tap t = tap_near(uv, msz);
  float4 f = between(points, t, 0);
  float alpha = lerp1(weight, t, (int2)(0));
  float2 cl = (float2)(f.x * 2.0f, f.y), cr = (float2)((f.z - 0.5f) * 2.0f, f.w);
  /* Most pixels are of one lens. With 0 the sum below is b, whatever a is. With 1 it is a but for the last bits, which seldom change what is stored */
  if (alpha > 0.0f) {
    a = yuv2rgb(n + 16, box(ly, cl, src, bs), box(lu, cl, src * 0.5f, bs), box(lv, cl, src * 0.5f, bs), one, fa);
    float3 k = STORE(a + 2.5e-7f);
    if (alpha >= 1.0f && all(STORE(a - 2.5e-7f) == k)) return k;
  }
  float3 b = yuv2rgb(n + 16, box(ry, cr, src, bs), box(ru, cr, src * 0.5f, bs), box(rv, cr, src * 0.5f, bs), one, fb);
  float la = alpha, ra = 1.0f - alpha;
  if (fmax(la, ra) > 0.0f) alpha = la * native_recip(la + ra);
  return STORE(fma((float3)(alpha), a - b, b));
}
#if VIEW
#define NUMBERS float n[52]; for (int i = 0; i < 39; i++) n[i] = g[i]; for (int i = 0; i < 13; i++) n[39 + i] = g[59 + i];
#else
#define NUMBERS float n[39]; for (int i = 0; i < 39; i++) n[i] = g[i];
#endif

/* params: the same numbers as the picture of that name. A work item makes SIDE by SIDE pixels, as one for every pixel takes a third longer: starting them is what costs.
 * Pictures cost as much again: with PACK the first yuv picture comes at once, without one in RGB, and with SMALL that of defringe.cl's kernel `small`, besides */
kernel void stitch_near(
#if PACK
                        write_only image2d_t luma, write_only image2d_t chroma,
#else
                        write_only image2d_t dst,
#endif
#if SMALL
                        write_only image2d_t little,
#endif
                        FROM) {
  int2 c = (int2)(get_global_id(0), get_global_id(1));
  float4 s[4];
  float bright = 0.0f;
  g += 8 * PARAMS;
  NUMBERS
  for (int i = 0; i < SIDE * SIDE; i++) {
    int2 to = SIDE * c + (int2)(i % SIDE, i / SIDE);
    float3 k = stitched((int2)(to.x, SIDE * get_global_size(1) - 1 - to.y), SIDE * (int2)(get_global_size(0), get_global_size(1)), n, THESE);
#if PACK
    s[i] = opened(k, STITCH_TEN);
#elif STITCH_TEN
    write_imagef(dst, to, (float4)(k * 64.0f / 65535.0f, 1.0f));
#else
    write_imagef(dst, to, (float4)(k / 255.0f, 1.0f));
#endif
#if SMALL
#if STITCH_TEN
    float3 q = k * 64.0f * (1.0f / 65535.0f), v = fma(fma(-q, 65535.0f, k * 64.0f), 1.0f / 65535.0f, q);      /* as the sampler gives it */
#else
    float3 v = unorm8(k);
#endif
    bright += smoothstep(0.85f, 0.95f, dot(v, (float3)(0.2126f, 0.7152f, 0.0722f))) * smoothstep(0.6f, 0.8f, fmin(v.x, fmin(v.y, v.z)));
    if (i == SIDE + 1) s[0].xyz = v;
#endif
  }
#if PACK
  pack_four(luma, chroma, c, s);
#endif
#if SMALL
  write_imagef(little, c, (float4)(s[0].xyz, bright / 16.0f));
#endif
}

/* pack1, from a picture. Two by two pixels */
kernel void pack_near(write_only image2d_t luma, write_only image2d_t chroma, read_only image2d_t rgb) {
  int2 c = (int2)(get_global_id(0), get_global_id(1));
  int deep = get_image_channel_data_type(rgb) != CLK_UNORM_INT8;
  float4 s[4];
  for (int i = 0; i < 4; i++) s[i] = opened(rint(read_imagef(rgb, PIX, 2 * c + (int2)(i & 1, i >> 1)).xyz * (deep ? 65535.0f / 64.0f : 255.0f)), deep);
  pack_four(luma, chroma, c, s);
}

/* unpack and pack2 or pack10 in one, into memory with the bytes of a file: `unit` bytes a sample. Four by two pixels */
#if TEN_OUT
typedef ushort unit;
#define PUT(v) (unit)(v)
#else
typedef uchar unit;
#define PUT(v) (unit)(v)
#endif
float4 again(float y, float2 uv) {
  constant float *m = YUV2RGB;
  float u = uv.x - m[16], v = uv.y - m[16];
  float3 r;
  r.x = fma(m[8], v, fma(m[0], y, fma(m[4], u, m[12])));
  r.y = fma(m[9], v, fma(m[1], y, fma(m[5], u, m[13])));
  r.z = fma(m[10], v, fma(m[2], y, fma(m[6], u, m[14])));
#if TEN_OUT
  return unorm10((float4)(rt_unorm10(r), 0.0f));
#else
  return (float4)(unorm8(rt_unorm8(clamp(r, 0.0f, 1.0f))), 0.0f);
#endif
}
#if TEN_OUT
#define TO2(c, q) convert_ushort_sat(clamp(to_yuv10(c, q), 0.0f, 1.0f) * 1023.0f + 0.5f)
#else
#define TO2(c, q) convert_uchar_sat(rt_unorm8((float3)(to_yuv8(c, q))).x)
#endif
#if TEN_OUT
#define VEC4 ushort4
#define VEC2 ushort2
#else
#define VEC4 uchar4
#define VEC2 uchar2
#endif
kernel void finish_near(global unit *dst, read_only image2d_t luma, read_only image2d_t chroma) {
  int2 g = (int2)(get_global_id(0), get_global_id(1)), size = get_image_dim(luma), p = (int2)(4 * g.x, 2 * g.y);
  float2 most = convert_float2(size / 2) - 0.5f;
  float4 c[8];
  for (int i = 0; i < 8; i++) {
    int2 q = p + (int2)(i & 3, i >> 2);
    float2 at = clamp((convert_float2(q) + 0.5f) * 0.5f, (float2)(0.5f), most);
    c[i] = again(read_imagef(luma, PIX, q).x, read_imagef(chroma, MID, at).xy);
  }
  constant float *y = RGB2YUV2, *u = y + 4, *v = y + 8;
  global VEC4 *row = (global VEC4 *)dst + p.y * (size.x / 4) + g.x;
  row[0] = (VEC4)(TO2(c[0], y), TO2(c[1], y), TO2(c[2], y), TO2(c[3], y));
  row[size.x / 4] = (VEC4)(TO2(c[4], y), TO2(c[5], y), TO2(c[6], y), TO2(c[7], y));
  global VEC2 *us = (global VEC2 *)(dst + size.x * size.y) + g.y * (size.x / 4) + g.x;
  us[0] = (VEC2)(TO2(c[4], u), TO2(c[6], u));
  us[size.x / 4 * (size.y / 2)] = (VEC2)(TO2(c[4], v), TO2(c[6], v));
}

#if DENOISE
#define UNIT (DEEP ? 4 : 1)
#define MOST (DEEP ? 1023 : 255)
#define SPAN(c) ((c) ? 224 * UNIT : 219 * UNIT)
#define ZERO(c) ((c) ? 128 * UNIT : 0)
#define LOW(c) ((c) ? 128 * UNIT : 16 * UNIT)
#if DEEP
#define STORED(v) (convert_int4_rte((v) * 65535.0f) >> 6)
#define AS_STORED(v) (convert_float4((v) << 6) / 65535.0f)
#else
#define STORED(v) convert_int4_rte((v) * 255.0f)
#define AS_STORED(v) (convert_float4(v) / 255.0f)
#endif
int4 scaled4(int4 d, int to, int span) { int4 v = (convert_int4(abs(d)) * to + span / 2) / span; return select(v, -v, d < 0); }
int4 whole4(int4 v, int c) { return FULL ? v : clamp(ZERO(c) + scaled4(v - LOW(c), MOST, SPAN(c)), 0, MOST); }
int4 limited4(int4 v, int c) { return FULL ? v : clamp(LOW(c) + scaled4(v - ZERO(c), SPAN(c), MOST), 0, MOST); }

/* shrink, into memory. Four pixels */
kernel void shrink_near(global uchar4 *dst, read_only image2d_t luma) {
  int2 g = (int2)(get_global_id(0), get_global_id(1)), p = (int2)(8 * g.x, 2 * g.y);
  int4 a = 0;
  for (int i = 0; i < 4; i++) {
    int2 q = p + (int2)(i & 1, i >> 1);
#define AT(k) read_imagef(luma, PIX, q + (int2)(2 * k, 0)).x
    a += whole4(STORED((float4)(AT(0), AT(1), AT(2), AT(3))), 0);
  }
#if DEEP
  a = convert_int4_rte(convert_float4(a) * 0.25f) * 255 / 1023;
#else
  a = (a + 2) >> 2;
#endif
  dst[g.y * get_global_size(0) + g.x] = convert_uchar4(a);
}

/* alike, for four. The quotient is that of whole numbers: tests/test_own_kernels.py goes through all of them */
int4 alike4(int4 d, int weight) {
#if DEEP
  d = 255 * (d + 1024) / 1023 - 256;
#endif
  d = convert_int4(abs(d));
  int4 q = convert_int4(convert_float4(max(3 * weight - 64 * d, 0) * 2) * native_recip(convert_float4(max(d, 1))) * 1.0000005f + 0.0001f);
  return select(q, (int4)(256), (int4)(weight) > 64 * d);
}
int4 mean4(int4 sum, int4 total) { return convert_int4(convert_float4(sum + total / 2) * native_recip(convert_float4(total)) * 1.0f + 0.00028f); }

/* average for the luma. A work item makes four by two pixels, which are in one block. cells: the bytes of the picture `cells`, 16 bits a number */
#define OTHERS(X) X(yuv6, 0) X(yuv5, 1) X(yuv4, 2) X(yuv2, 3) X(yuv1, 4) X(yuv0, 5)
kernel void average_luma(write_only image2d_t dst, read_only image2d_t yuv0, read_only image2d_t yuv1, read_only image2d_t yuv2, read_only image2d_t yuv3, read_only image2d_t yuv4,
                         read_only image2d_t yuv5, read_only image2d_t yuv6, global const short4 *cells) {
  int2 p = (int2)(4 * get_global_id(0), 2 * get_global_id(1)), size = get_image_dim(yuv3), blocks = size / BLOCK, b = min(p / BLOCK, blocks - 1);
  global const short4 *cell = cells + b.y * blocks.x + b.x;
  int step = blocks.x * blocks.y;
  int4 set = convert_int4(cell[6 * step]), was[2], total[2], sum[2];
#define FOUR(im, q) whole4(STORED((float4)(read_imagef(im, PIX, (q)).x, read_imagef(im, PIX, (q) + (int2)(1, 0)).x, read_imagef(im, PIX, (q) + (int2)(2, 0)).x, read_imagef(im, PIX, (q) + (int2)(3, 0)).x)), 0)
  for (int j = 0; j < 2; j++) { was[j] = FOUR(yuv3, p + (int2)(0, j)); total[j] = OWN; sum[j] = was[j] * OWN; }
#define ADD_LUMA(im, k) { int4 m = convert_int4(cell[k * step]); if (m.z > 0) for (int j = 0; j < 2; j++) { \
    int4 v = FOUR(im, p + m.xy + (int2)(0, j)), w = min(alike4(v - was[j], set.z), m.z); total[j] += w; sum[j] += w * v; } }
  OTHERS(ADD_LUMA)
  for (int j = 0; j < 2; j++) {
    float4 v = AS_STORED(limited4(clamp(mean4(sum[j], total[j]), was[j] - set.x, was[j] + set.x), 0));
    write_imagef(dst, p + (int2)(0, j), (float4)(v.x)); write_imagef(dst, p + (int2)(1, j), (float4)(v.y));
    write_imagef(dst, p + (int2)(2, j), (float4)(v.z)); write_imagef(dst, p + (int2)(3, j), (float4)(v.w));
  }
}
/* For the chroma: two pixels, u and v of each */
kernel void average_chroma(write_only image2d_t dst, read_only image2d_t yuv0, read_only image2d_t yuv1, read_only image2d_t yuv2, read_only image2d_t yuv3, read_only image2d_t yuv4,
                           read_only image2d_t yuv5, read_only image2d_t yuv6, global const short4 *cells) {
  int2 p = (int2)(2 * get_global_id(0), get_global_id(1)), size = get_image_dim(yuv3), blocks = 2 * size / BLOCK, b = min(p / (BLOCK / 2), blocks - 1);
  global const short4 *cell = cells + b.y * blocks.x + b.x;
  int step = blocks.x * blocks.y;
#define TWO(im, q) whole4(STORED((float4)(read_imagef(im, PIX, (q)).xy, read_imagef(im, PIX, (q) + (int2)(1, 0)).xy)), 1)
  int4 set = convert_int4(cell[6 * step]), was = TWO(yuv3, p), total = OWN, sum = was * OWN;
#define ADD_CHROMA(im, k) { int4 m = convert_int4(cell[k * step]); if (m.w > 0) { \
    int4 v = TWO(im, p + (m.xy >> 1)), w = min(alike4(v - was, set.z), m.w); total += w; sum += w * v; } }
  OTHERS(ADD_CHROMA)
  float4 v = AS_STORED(limited4(clamp(mean4(sum, total), was - set.y, was + set.y), 1));
  write_imagef(dst, p, (float4)(v.xy, 0.0f, 1.0f)); write_imagef(dst, p + (int2)(1, 0), (float4)(v.zw, 0.0f, 1.0f));
}
#endif
