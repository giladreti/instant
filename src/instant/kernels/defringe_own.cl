/* Comes after defringe.cl: the same numbers for our own process with less work, as own.cl. What two bytes hold is unpacked once, not for every pixel that looks at it.
 * exp() is reckoned once for each row and distance: across for `light_across`, in rows from n.y on for `grid_across` */
kernel void fades(write_only image2d_t dst, read_only image2d_t im) {
  int2 p = (int2)(get_global_id(0), get_global_id(1)), n = get_image_dim(im);
  int i = p.x;
  float w;
  if (p.y < n.y) { float wide = REACH * stretch(p.y, n.y); w = exp(-0.5f * i * i / (wide * wide)); }
  else { int rows = get_global_size(1) - n.y; float wide = FADE * stretch(p.y - n.y, rows); w = exp(-fabs((float)i) / wide); }
  write_imagef(dst, p, (float4)(w));
}
kernel void light_across_near(write_only image2d_t dst, read_only image2d_t im, read_only image2d_t fade) {
  int2 p = (int2)(get_global_id(0), get_global_id(1)), n = get_image_dim(im);
  float s = 0.0f, t = 0.0f;
  int r = (int)ceil(2.5f * (REACH * stretch(p.y, n.y)));
  for (int i = -r; i <= r; i++) {
    float w = read_imagef(fade, PIX, (int2)(abs(i), p.y)).x;
    int x = p.x + i;
    s += w * read_imagef(im, PIX, (int2)(x < 0 ? x + n.x : x >= n.x ? x - n.x : x, p.y)).w; t += w;
  }
  write_imagef(dst, p, (float4)(split(s / t), 0.0f, 1.0f));
}
/* cell() of every cell */
kernel void open_cells(write_only image2d_t dst, read_only image2d_t im) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  write_imagef(dst, p, cell(im, p));
}
kernel void open_light(write_only image2d_t dst, read_only image2d_t im) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  write_imagef(dst, p, (float4)(joined(read_imagef(im, PIX, p).xy)));
}
kernel void grid_across_near(write_only image2d_t dst, read_only image2d_t im, read_only image2d_t fade) {
  int2 p = (int2)(get_global_id(0), get_global_id(1)), n = get_image_dim(im);
  int rows = n.y / BINS, y = p.y % rows, r = (int)ceil(16.0f / FADE * (FADE * stretch(y, rows)));
  float t = 0.0f;
  float4 s = 0.0f;
  for (int i = -r; i <= r; i++) { float w = read_imagef(fade, PIX, (int2)(abs(i), get_image_height(fade) - rows + y)).x; s += w * read_imagef(im, PIX, (int2)(around(p.x / 2 + i, n.x), p.y)); t += w; }
  write_imagef(dst, p, packed(s / t, p.x & 1));
}
kernel void grid_down_near(write_only image2d_t dst, read_only image2d_t im) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  int rows = get_global_size(1) / BINS, bin = p.y / rows, y = p.y % rows;
  float4 s = 0.0f;
  float t = 0.0f;
  for (int i = -16; i <= 16; i++) {
    float w = exp(-fabs((float)i) / FADE);
    for (int b = max(bin - 1, 0); b <= min(bin + 1, BINS - 1); b++)
      s += w * (b == bin ? 1.0f : 0.1f) * read_imagef(im, PIX, (int2)(p.x / 2, b * rows + clamp(y + i, 0, rows - 1)));
    t += w;
  }
  write_imagef(dst, p, packed(s / (1.2f * t), p.x & 1));
}
float light_near(read_only image2d_t im, float2 at) {
  int2 n = get_image_dim(im), i = convert_int2(floor(at)); float2 f = at - floor(at);
  int x0 = i.x < 0 ? i.x + n.x : i.x, x1 = i.x + 1 >= n.x ? i.x + 1 - n.x : i.x + 1;
  return mix(mix(read_imagef(im, PIX, (int2)(x0, i.y)).x, read_imagef(im, PIX, (int2)(x1, i.y)).x, f.x),
             mix(read_imagef(im, PIX, (int2)(x0, i.y + 1)).x, read_imagef(im, PIX, (int2)(x1, i.y + 1)).x, f.x), f.y);
}
float4 grid_near(read_only image2d_t im, float2 at, float y) {
  int2 n = get_image_dim(im); n.y /= BINS;
  int2 i = convert_int2(floor(at)); float2 f = at - floor(at);
  float z = clamp(y, 0.0f, 1.0f) * (BINS - 1); int b = min((int)z, BINS - 2); z -= b;
  float4 s = 0.0f;
  int xs[2] = {i.x < 0 ? i.x + n.x : i.x, i.x + 1 >= n.x ? i.x + 1 - n.x : i.x + 1}, ys[2] = {clamp(i.y, 0, n.y - 1), clamp(i.y + 1, 0, n.y - 1)};
  for (int k = 0; k < 8; k++) {
    int3 o = (int3)(k & 1, k >> 1 & 1, k >> 2);
    float w = (o.x ? f.x : 1.0f - f.x) * (o.y ? f.y : 1.0f - f.y) * (o.z ? z : 1.0f - z);
    s += w * read_imagef(im, PIX, (int2)(xs[o.x], (b + o.z) * n.y + ys[o.y]));
  }
  return s;
}
float4 defringed(int2 p, read_only image2d_t rgb, read_only image2d_t light, read_only image2d_t grid) {
  float4 in = read_imagef(rgb, PIX, p);
  float3 c = in.xyz;
  float2 at = convert_float2(p) + 0.5f;
  float y = luma(c), near = light_near(light, at / 4.0f - 0.5f);
  float2 is = chroma(c);
  /* else `most`, `hue` or the last factor is 0 below, whatever the grid has */
  if (near > 0.0f && y > 0.1f && y < 0.85f && is.x > 0.0f && is.y < 0.8f * fmax(is.x, 1e-3f) + 1e-6f && (y < 0.6801f || is.y > -0.6001f * is.x)) {
    float4 g = grid_near(grid, at / (4.0f * CELL) - 0.5f, y);
    float known = g.z / (g.z + 2e-3f);
    float2 seen = g.xy / (g.z + 1e-5f);
    float violet = violetness(is);
    float2 ought = mix(0.4f * is, seen, known * (1.0f - 0.7f * violet * (1.0f - violetness(seen))));
    ought.x = fmax(ought.x, 0.25f * is.x);
    ought.y = fmin(ought.y, is.y > 0.0f ? is.y * fmin(ought.x / fmax(is.x, 1e-3f), 1.0f) : 0.4f * is.y);
    float2 more = is - ought;
    float size = length(more) + 1e-6f;
    float hue = smoothstep(0.3f, 0.7f, more.x / size) * (1.0f - smoothstep(0.4f, 0.8f, is.y / fmax(is.x, 1e-3f)));
    float most = 2.0f * STRENGTH * near * smoothstep(0.1f, 0.35f, y);
    most *= mix(1.0f - smoothstep(0.5f, 0.68f, y), 1.0f - smoothstep(0.68f, 0.85f, y), violet);
    float take = hue * most * (1.0f - exp(-size / (most + 1e-6f))) / size * (1.0f - white(c));
    float2 d = -take * more;
    c += (float3)(1.5748f * d.y, -0.1873f * d.x - 0.4681f * d.y, 1.8556f * d.x);
  }
#if TEN
  c = rint(clamp(c, 0.0f, 1.0f) * 65535.0f / 64.0f) * 64.0f / 65535.0f;
#endif
  return (float4)(c, in.w);
}
kernel void defringe_near(write_only image2d_t dst, read_only image2d_t rgb, read_only image2d_t light, read_only image2d_t grid) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  write_imagef(dst, p, defringed(p, rgb, light, grid));
}
