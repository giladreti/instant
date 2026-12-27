/* The SDK's defringe around its network, after instant/sdkdefringe.py. The including program defines FLIP: the SDK's picture has its
 * bottom row first. Its colours are OpenCV's YCrCb in 14 bits, taken from the first pixel of each two by two. */
constant sampler_t PIX = CLK_NORMALIZED_COORDS_FALSE | CLK_ADDRESS_CLAMP_TO_EDGE | CLK_FILTER_NEAREST;

int2 turned(int2 p, int h) { return FLIP ? (int2)(p.x, h - 1 - p.y) : p; }

int3 yuv(read_only image2d_t rgb, int2 p) {
  int3 c = convert_int3_rte(read_imagef(rgb, PIX, turned(p, get_image_height(rgb))).xyz * 255.0f);
  int y = (c.x * 4899 + c.y * 9617 + c.z * 1868 + 8192) >> 14;
  return clamp((int3)(y, ((c.z - y) * 9246 + (128 << 14) + 8192) >> 14, ((c.x - y) * 11686 + (128 << 14) + 8192) >> 14), 0, 255);
}

/* What the detector and the network see: brightness and the two colours, each made small by itself. In the SDK's row order. */
kernel void seen(write_only image2d_t dst, unsigned int frame, read_only image2d_t rgb) {
  int2 p = (int2)(get_global_id(0), get_global_id(1)), n = (int2)(get_global_size(0), get_global_size(1)), s = get_image_dim(rgb);
  Four f = four(p, s, n);
  int y = blend(f, (int4)(yuv(rgb, f.a).x, yuv(rgb, (int2)(f.b.x, f.a.y)).x, yuv(rgb, (int2)(f.a.x, f.b.y)).x, yuv(rgb, f.b).x));
  f = four(p, s / 2, n);
  int3 a = yuv(rgb, 2 * f.a), b = yuv(rgb, 2 * (int2)(f.b.x, f.a.y)), c = yuv(rgb, 2 * (int2)(f.a.x, f.b.y)), d = yuv(rgb, 2 * f.b);
  write_imagef(dst, p, (float4)((float)y, (float)blend(f, (int4)(a.y, b.y, c.y, d.y)), (float)blend(f, (int4)(a.z, b.z, c.z, d.z)), 255.0f) / 255.0f);
}

/* What to add to colour k (0 or 1) at p of the picture of half the size. `change` has what to add to the first colour above what to
 * add to the second, or no numbers when there are no fringes. */
bool none(read_only image2d_t change) { return !isfinite(read_imagef(change, PIX, (int2)(0, 0)).x); }
int changed(read_only image2d_t change, int2 p, int k, int c) {
  int2 n = get_image_dim(change) / (int2)(1, 2), o = (int2)(0, k * n.y);
  Place f = place(p, n);
  float d = blend_float(f, (float4)(read_imagef(change, PIX, f.a + o).x, read_imagef(change, PIX, (int2)(f.b.x, f.a.y) + o).x,
                                    read_imagef(change, PIX, (int2)(f.a.x, f.b.y) + o).x, read_imagef(change, PIX, f.b + o).x));
  return clamp(convert_int_rte((float)c + d), 0, 255);
}

kernel void apply(write_only image2d_t dst, unsigned int frame, read_only image2d_t rgb, read_only image2d_t change) {
  int2 p = (int2)(get_global_id(0), get_global_id(1)), q = turned(p, get_image_height(rgb));
  if (none(change)) { write_imagef(dst, p, read_imagef(rgb, PIX, p)); return; }
  int3 c = yuv(rgb, q / 2 * 2);
  int y = yuv(rgb, q).x, u = changed(change, q / 2, 0, c.y) - 128, v = changed(change, q / 2, 1, c.z) - 128;
  int3 r = clamp(y + (((int3)(v * 22970, v * -11700 + u * -5638, u * 29032) + 8192) >> 14), 0, 255);
  write_imagef(dst, p, (float4)(convert_float3(r) / 255.0f, 1.0f));
}

/* The same two for the first YUV picture of a video export, one grey picture as in export.cl. `seen` is grey here too, y, u and v
 * below each other. TEN: it has 10 bits, the high ones of 16, and is cut to 8. */
#if TEN
int grey(read_only image2d_t im, int2 p) { return min(convert_int_rte((float)(convert_int_rte(read_imagef(im, PIX, p).x * 65535.0f) >> 6) / 4.0f), 255); }
float raw(int c) { return (float)c / 65535.0f; }
float level(int c) { return (float)(c << 8) / 65535.0f; }
#else
int grey(read_only image2d_t im, int2 p) { return convert_int_rte(read_imagef(im, PIX, p).x * 255.0f); }
float raw(int c) { return (float)c / 255.0f; }
float level(int c) { return raw(c); }
#endif
kernel void seen_encoded(write_only image2d_t dst, unsigned int frame, read_only image2d_t im) {
  int2 p = (int2)(get_global_id(0), get_global_id(1)), n = (int2)(get_global_size(0), get_global_size(1) / 3), s = get_image_dim(im);
  int k = p.y / n.y;
  s.y = s.y / 3 * 2;
  int2 o = k ? (int2)((k - 1) * s.x / 2, s.y) : (int2)(0, 0);
  Four f = four((int2)(p.x, p.y % n.y), k ? s / 2 : s, n);
  write_imagef(dst, p, (float4)(raw(blend(f, (int4)(grey(im, o + f.a), grey(im, o + (int2)(f.b.x, f.a.y)), grey(im, o + (int2)(f.a.x, f.b.y)), grey(im, o + f.b))))));
}
kernel void apply_encoded(write_only image2d_t dst, unsigned int frame, read_only image2d_t im, read_only image2d_t change) {
  int2 p = (int2)(get_global_id(0), get_global_id(1)), s = get_image_dim(im);
  int h = s.y / 3 * 2, k = p.x >= s.x / 2;
  if (isnan(read_imagef(change, PIX, (int2)(0, 0)).x)) { write_imagef(dst, p, read_imagef(im, PIX, p)); return; }
  int c = grey(im, p);
  if (p.y >= h && !none(change)) c = changed(change, (int2)(p.x - k * s.x / 2, p.y - h), k, c);
  write_imagef(dst, p, (float4)(level(c)));
}
