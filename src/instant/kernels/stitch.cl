/* The SDK's double-fisheye stitch, operation for operation
 * (its program DynamicStitchDoubleFisheye2TextureStitchProgram_YUV). */
constant sampler_t LIN = CLK_NORMALIZED_COORDS_TRUE | CLK_ADDRESS_CLAMP_TO_EDGE | CLK_FILTER_LINEAR;
constant sampler_t PIX = CLK_NORMALIZED_COORDS_FALSE | CLK_ADDRESS_CLAMP_TO_EDGE | CLK_FILTER_NEAREST;

/* Where a direction of the picture's sphere is in the lens maps: rotated -> equirect. */
float2 sphere_uv(float px, float cp, float pz, const float *m) {
  float x = fma(m[8], pz, fma(m[0], px, fma(m[4], cp, m[12])));
  float y = fma(m[9], pz, fma(m[1], px, fma(m[5], cp, m[13])));
  float z = fma(m[10], pz, fma(m[2], px, fma(m[6], cp, m[14])));
  float n = native_rsqrt(fma(x, x, fma(y, y, z * z)));
  x *= n; y *= n; z *= n;
#if VIEW                                      /* the viewer has no arcs in its shader, so not the rough ones of the panorama's */
  float phi = acos(clamp(y, -1.0f, 1.0f)), t = atan2(-x, z);
#else
  float phi = gl_acos(y), t = gl_atan2(-x, z);
#endif
  if (0.0f >= t) t += 6.283185482025146484375f;
  return clamp((float2)(0.15915493667125701904296875f * t, phi * 0.3183098733425140380859375f), 0.0f, 1.0f);
}
/* The same for a pixel of the panorama. */
float2 map_plane_uv(float2 uv, const float *m) {
  float th = 6.283185482025146484375f * uv.x, ph = PI_F * (1.0f - uv.y);
  float sp = native_sin(ph), cp = native_cos(ph);
  return sphere_uv(-sp * native_sin(th), cp, sp * native_cos(th), m);
}

/* tex2DBiLinear: bilinear between texel centres; x wraps, y is held at the edge. Four texels and the weights. */
typedef struct { int2 a, b, c, d; float2 w; } Tap;
Tap tap(float2 c, int2 sz) {
  float2 p = c * convert_float2(sz), f = p - floor(p), i = floor(p);
  int2 lo = convert_int2(i) - convert_int2(select((int2)(0), (int2)(1), f < 0.5f));
  float2 w = f + select((float2)(-0.5f), (float2)(0.5f), f < 0.5f);
  int x0 = (lo.x % sz.x + sz.x) % sz.x, x1 = ((lo.x + 1) % sz.x + sz.x) % sz.x;
  int y0 = clamp(lo.y, 0, sz.y - 1), y1 = clamp(lo.y + 1, 0, sz.y - 1);
  Tap t = {(int2)(x0, y0), (int2)(x1, y0), (int2)(x0, y1), (int2)(x1, y1), w};
  return t;
}
/* The value at `at` in four planes of height h stacked in one float image. */
float4 stack4(read_only image2d_t m, int2 at, int h) {
  return (float4)(read_imagef(m, PIX, at).x, read_imagef(m, PIX, at + (int2)(0, h)).x,
                  read_imagef(m, PIX, at + (int2)(0, 2 * h)).x, read_imagef(m, PIX, at + (int2)(0, 3 * h)).x);
}
float4 lerp4(read_only image2d_t m, Tap t, int h) {
  float4 a = stack4(m, t.a, h), b = stack4(m, t.c, h);
  a = fma((float4)(t.w.x), stack4(m, t.b, h) - a, a);
  b = fma((float4)(t.w.x), stack4(m, t.d, h) - b, b);
  return fma((float4)(t.w.y), b - a, a);
}
float lerp1(read_only image2d_t m, Tap t, int2 at) {
  float a = read_imagef(m, PIX, t.a + at).x, b = read_imagef(m, PIX, t.c + at).x;
  a = fma(t.w.x, read_imagef(m, PIX, t.b + at).x - a, a);
  b = fma(t.w.x, read_imagef(m, PIX, t.d + at).x - b, b);
  return fma(t.w.y, b - a, a);
}
float3 gains(read_only image2d_t m, Tap t, int first, int h) {
  return (float3)(lerp1(m, t, (int2)(0, first)), lerp1(m, t, (int2)(0, first + h)), lerp1(m, t, (int2)(0, first + 2 * h)));
}
/* Image fusion's gains for the two lenses, 1 without it; the SDK looks its maps up half a texel off. They have 200x100 points, whatever the lens map has */
void fusion_gains(read_only image2d_t maps, float2 uv, int2 msz, float3 *a, float3 *b) {
  *a = *b = (float3)(1.0f);
  if (get_image_height(maps) <= 5 * msz.y) return;
  Tap g = tap(uv, (int2)(200, 100));
  *a = gains(maps, g, 5 * msz.y, 100); *b = gains(maps, g, 5 * msz.y + 300, 100);
}

/* boxSampling: the mean over a box of source pixels, taken two pixels at a time with the
 * hardware's bilinear filter. PLAIN: the largest box that is one sample. */
float box(read_only image2d_t im, float2 c, float2 size, float2 bs) {
  if (fmax(bs.x, bs.y) <= PLAIN) return read_imagef(im, LIN, c).x;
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
float3 yuv2rgb(const float *cm, float y, float u, float v, float3 gain, float3 fuse) {
  u -= cm[16]; v -= cm[16];
  float3 c;
  c.x = fma(cm[8], v, fma(cm[0], y, fma(cm[4], u, cm[12])));
  c.y = fma(cm[9], v, fma(cm[1], y, fma(cm[5], u, cm[13])));
  c.z = fma(cm[10], v, fma(cm[2], y, fma(cm[6], u, cm[14])));
  c = fma(gain, c, (float3)(1.0f));
  return clamp(fma(c, fuse, (float3)(-1.0f)), 0.0f, 1.0f);
}

/* Mesh coordinates of a pixel from the two tables of mesh.axis and mesh.slopes: the quad's upper left triangle
 * reckons x from the low vertex and y from the high one, the lower right triangle the reverse.
 * Distances are multiples of 1/512 and widths of 1/256, so the comparison is exact. */
float2 mesh_uv(int2 p, read_only image2d_t params) {
  float4 x = stack4(params, (int2)(p.x, 0), 1), y = stack4(params, (int2)(p.y, 4), 1);
  int k = (int)((x.w - read_imagef(params, PIX, (int2)(39, 8)).x) * 768.0f) + (int)((y.w - read_imagef(params, PIX, (int2)(40, 8)).x) * 256.0f);
  float sx = read_imagef(params, PIX, (int2)(41 + k, 8)).x, sy = read_imagef(params, PIX, (int2)(50 + k, 8)).x;
  if ((long)(y.z * 512.0f) * (long)(x.w * 256.0f) > (long)(x.z * 512.0f) * (long)(y.w * 256.0f))
    return (float2)(fma(x.z * sx, x.y - x.x, x.x), fma((y.w - y.z) * sy, y.x - y.y, y.y));
  return (float2)(fma((x.w - x.z) * sx, x.x - x.y, x.y), fma(y.z * sy, y.y - y.x, y.x));
}

/* The numbers of `params` and where the pixel is in the lens maps; false where a view shows nothing. */
bool place(int2 p, read_only image2d_t params, float *n, float2 *uv) {
  for (int i = 0; i < 39; i++) n[i] = read_imagef(params, PIX, (int2)(i, 8)).x;
#if VIEW
  float v[13];
  float3 ray;
  for (int i = 0; i < 13; i++) v[i] = read_imagef(params, PIX, (int2)(59 + i, 8)).x;
  if (!view_ray(p, (int2)(get_global_size(0), get_global_size(1)), v, &ray)) return false;
  *uv = sphere_uv(ray.x, ray.y, ray.z, n);
#else
  *uv = map_plane_uv(mesh_uv(p, params), n);
#endif
  return true;
}

float3 stitch_pixel(float2 uv, int2 msz, float2 src, float2 bs, const float *cm, read_only image2d_t maps,
                    read_only image2d_t ly, read_only image2d_t lu, read_only image2d_t lv,
                    read_only image2d_t ry, read_only image2d_t ru, read_only image2d_t rv) {
  float3 fa, fb, one = (float3)(1.0f);
  fusion_gains(maps, uv, msz, &fa, &fb);
  uv.y = fma(uv.y, (float)msz.y - 1.0f, 0.5f) * native_recip((float)msz.y);
  uv.x = fma(0.5f, native_recip((float)msz.x), uv.x);
  Tap t = tap(uv, msz);
  float4 f = lerp4(maps, t, msz.y);
  float alpha = lerp1(maps, t, (int2)(0, 4 * msz.y));
  float2 cl = (float2)(f.x * 2.0f, f.y), cr = (float2)((f.z - 0.5f) * 2.0f, f.w);
  float3 a = yuv2rgb(cm, box(ly, cl, src, bs), box(lu, cl, src * 0.5f, bs), box(lv, cl, src * 0.5f, bs), one, fa);
  float3 b = yuv2rgb(cm, box(ry, cr, src, bs), box(ru, cr, src * 0.5f, bs), box(rv, cr, src * 0.5f, bs), one, fb);
  float la = alpha, ra = 1.0f - alpha;
  if (fmax(la, ra) > 0.0f) alpha = la * native_recip(la + ra);
  return fma((float3)(alpha), a - b, b);
}

/* The filter kernel, as ffmpeg's program_opencl calls it.
 *   main    only gives the output its format (rgba)
 *   params  float: rows 0-3 the mesh table of x, 4-7 that of y, row 8 the numbers: rotation (16), colour matrix (16),
 *           chroma offset, box width and height, map width and height, source width and height, then mesh.slopes
 *           and for a view (VIEW) the numbers of view_ray
 *   maps    float: five planes one below the other: the lens map's left u, v and right u, v, the left lens's weight;
 *           with image fusion six more: the gains of red, green and blue, left lens and right */
kernel void stitch(write_only image2d_t dst, unsigned int frame, read_only image2d_t main, read_only image2d_t params, read_only image2d_t maps,
                   read_only image2d_t ly, read_only image2d_t lu, read_only image2d_t lv,
                   read_only image2d_t ry, read_only image2d_t ru, read_only image2d_t rv) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  float n[39];
  float2 uv;
  float3 v = (float3)(0.0f);
  if (place(p, params, n, &uv)) v = stitch_pixel(uv, convert_int2(vload2(0, n + 35)), vload2(0, n + 37), vload2(0, n + 33), n + 16, maps, ly, lu, lv, ry, ru, rv);
  /* the first row of the SDK's framebuffer is the bottom row of its image */
  int2 at = (int2)(p.x, get_global_size(1) - 1 - p.y);
#if TEN                                        /* for video export: 10 bits, in the high bits of 16 */
  write_imagef(dst, at, (float4)(rt_unorm10(v) * 64.0f / 65535.0f, 1.0f));
#else
  write_imagef(dst, at, (float4)(rt_unorm8(v) / 255.0f, 1.0f));
#endif
}
