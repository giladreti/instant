/* The SDK's double-fisheye stitch, operation for operation
 * (its program DynamicStitchDoubleFisheye2TextureStitchProgram_YUV). */
constant sampler_t LIN = CLK_NORMALIZED_COORDS_TRUE | CLK_ADDRESS_CLAMP_TO_EDGE | CLK_FILTER_LINEAR;

/* Direction of an output pixel in the lens maps: equirect -> sphere -> rotated -> equirect. */
float2 map_plane_uv(float2 uv, constant float *m) {
  float th = 6.283185482025146484375f * uv.x, ph = PI_F * (1.0f - uv.y);
  float sp = native_sin(ph), cp = native_cos(ph);
  float px = -sp * native_sin(th), pz = sp * native_cos(th);
  float x = fma(m[8], pz, fma(m[0], px, fma(m[4], cp, m[12])));
  float y = fma(m[9], pz, fma(m[1], px, fma(m[5], cp, m[13])));
  float z = fma(m[10], pz, fma(m[2], px, fma(m[6], cp, m[14])));
  float n = native_rsqrt(fma(x, x, fma(y, y, z * z)));
  x *= n; y *= n; z *= n;
  float phi = gl_acos(y), t = gl_atan2(-x, z);
  if (0.0f >= t) t += 6.283185482025146484375f;
  return clamp((float2)(0.15915493667125701904296875f * t, phi * 0.3183098733425140380859375f), 0.0f, 1.0f);
}

typedef struct { int4 at; float2 w; } Tap;   /* four texel offsets and the weights */

/* tex2DBiLinear: bilinear between texel centres; x wraps, y is held at the edge. */
Tap tap(float2 c, int2 sz) {
  float2 p = c * convert_float2(sz), f = p - floor(p), i = floor(p);
  int2 lo = convert_int2(i) - convert_int2(select((int2)(0), (int2)(1), f < 0.5f));
  float2 w = f + select((float2)(-0.5f), (float2)(0.5f), f < 0.5f);
  int x0 = (lo.x % sz.x + sz.x) % sz.x, x1 = ((lo.x + 1) % sz.x + sz.x) % sz.x;
  int y0 = clamp(lo.y, 0, sz.y - 1), y1 = clamp(lo.y + 1, 0, sz.y - 1);
  Tap t = {(int4)(y0 * sz.x + x0, y0 * sz.x + x1, y1 * sz.x + x0, y1 * sz.x + x1), w};
  return t;
}
#define LERP(T, NAME)                                                              \
  T NAME(global const T *m, Tap t) {                                               \
    T a = m[t.at.x], b = m[t.at.z];                                                \
    a = fma((T)(t.w.x), m[t.at.y] - a, a);                                         \
    b = fma((T)(t.w.x), m[t.at.w] - b, b);                                         \
    return fma((T)(t.w.y), b - a, a);                                              \
  }
LERP(float4, lerp4)
LERP(float, lerp1)

/* boxSampling: the mean over a box of source pixels, taken two pixels at a time with the
 * hardware's bilinear filter. */
float box(read_only image2d_t im, float2 c, float2 size, float2 bs) {
  if (fmax(bs.x, bs.y) <= 2.0f) return read_imagef(im, LIN, c).x;
  float2 h = bs * 0.5f, a = fma(c, size, -h), b = fma(c, size, h);
  float2 texel = (float2)(native_recip(size.x), native_recip(size.y));
  int xe = (int)ceil(b.x), ye = (int)ceil(b.y);
  float area = 0.0f, sum = 0.0f;
  for (int yi = (int)floor(a.y); yi < ye; yi += 2) {
    float y0 = fmax((float)yi, a.y), y2 = (float)yi + 2.0f, y1 = fmin(y2, b.y);
    float yh = y1 - y0, ys = (y0 + y1) * 0.5f * texel.y;
    for (int xi = (int)floor(a.x); xi < xe; xi += 2) {
      float x0 = fmax((float)xi, a.x), x2 = (float)xi + 2.0f, x1 = fmin(x2, b.x);
      float s = (x1 - x0) * yh;
      sum = fma(read_imagef(im, LIN, (float2)((x0 + x1) * 0.5f * texel.x, ys)).x, s, sum);
      area += s;
      if (x2 >= b.x) break;
    }
    if (y2 >= b.y) break;
  }
  if (area <= 0.001f) return read_imagef(im, LIN, c).x;
  return sum * native_recip(area);
}

/* cm: the SDK's colour matrix (column major), then the chroma offset.  `gain` and `fuse` are the
 * colour-adjust and image-fusion values, 1 when those are off; (v + 1) * fuse - 1 still rounds. */
float3 yuv2rgb(constant float *cm, float y, float u, float v, float3 gain, float3 fuse) {
  u -= cm[16]; v -= cm[16];
  float3 c;
  c.x = fma(cm[8], v, fma(cm[0], y, fma(cm[4], u, cm[12])));
  c.y = fma(cm[9], v, fma(cm[1], y, fma(cm[5], u, cm[13])));
  c.z = fma(cm[10], v, fma(cm[2], y, fma(cm[6], u, cm[14])));
  c = fma(gain, c, (float3)(1.0f));
  return clamp(fma(c, fuse, (float3)(-1.0f)), 0.0f, 1.0f);
}

float3 stitch_pixel(int2 p, int2 out, int2 mesh, int2 msz, float2 src, float2 bs,
                    constant float *rot, constant float *cm,
                    global const float4 *uvmap, global const float *amap,
                    read_only image2d_t ly, read_only image2d_t lu, read_only image2d_t lv,
                    read_only image2d_t ry, read_only image2d_t ru, read_only image2d_t rv) {
  float2 o = (float2)(mesh_coord(p.x, out.x, mesh.x), mesh_coord(p.y, out.y, mesh.y));
  float2 uv = map_plane_uv(o, rot);
  uv.y = fma(uv.y, (float)msz.y - 1.0f, 0.5f) * native_recip((float)msz.y);
  uv.x = fma(0.5f, native_recip((float)msz.x), uv.x);
  Tap t = tap(uv, msz);
  float4 f = lerp4(uvmap, t);
  float alpha = lerp1(amap, t);
  float2 cl = (float2)(f.x * 2.0f, f.y), cr = (float2)((f.z - 0.5f) * 2.0f, f.w);
  float3 one = (float3)(1.0f);
  float3 a = yuv2rgb(cm, box(ly, cl, src, bs), box(lu, cl, src * 0.5f, bs), box(lv, cl, src * 0.5f, bs), one, one);
  float3 b = yuv2rgb(cm, box(ry, cr, src, bs), box(ru, cr, src * 0.5f, bs), box(rv, cr, src * 0.5f, bs), one, one);
  float la = alpha, ra = 1.0f - alpha;
  if (fmax(la, ra) > 0.0f) alpha = la * native_recip(la + ra);
  return fma((float3)(alpha), a - b, b);
}
