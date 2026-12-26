/* The stitch of a photo: both lenses side by side in one RGB picture (DynamicStitchDoubleFisheyeStitchProgram). Follows stitch.cl. */
float3 box3(read_only image2d_t im, float2 c, float2 size, float2 bs) {
  if (fmax(bs.x, bs.y) <= PLAIN) return read_imagef(im, LIN, c).xyz;
  float2 h = bs * 0.5f, a = fma(c, size, -h), b = fma(c, size, h);
  float2 texel = (float2)(native_recip(size.x), native_recip(size.y));
  int xe = (int)ceil(b.x), ye = (int)ceil(b.y);
  float area = 0.0f;
  float3 sum = (float3)(0.0f);
  for (int yi = (int)floor(a.y); yi < ye; yi += 2) {
    float y0 = fmax((float)yi, a.y), y2 = (float)yi + 2.0f, y1 = fmin(y2, b.y);
    float yh = y1 - y0, ys = (y0 + y1) * 0.5f * texel.y;
    for (int xi = (int)floor(a.x); xi < xe; xi += 2) {
      float x0 = fmax((float)xi, a.x), x2 = (float)xi + 2.0f, x1 = fmin(x2, b.x);
      float s = (x1 - x0) * yh;
      sum = fma(read_imagef(im, LIN, (float2)((x0 + x1) * 0.5f * texel.x, ys)).xyz, (float3)(s), sum);
      area += s;
      if (x2 >= b.x) break;
    }
    if (y2 >= b.y) break;
  }
  if (area <= 0.001f) return read_imagef(im, LIN, c).xyz;
  return sum * native_recip(area);
}

/* The shader adds a ten-millionth to red; then the (v + 1) * 1 - 1 of colour adjustment, which is off, and (v + 1) * gain - 1 of image fusion */
float3 fused(float3 c, float3 gain) { return clamp(fma(c + (float3)(1.0000000116860974e-07f, 0.0f, 0.0f) + 1.0f, gain, (float3)(-1.0f)), 0.0f, 1.0f); }

kernel void photo(write_only image2d_t dst, unsigned int frame, read_only image2d_t src, read_only image2d_t params, read_only image2d_t maps) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  float n[39];
  float2 uv;
  int2 at = (int2)(p.x, get_global_size(1) - 1 - p.y);
  if (!place(p, params, n, &uv)) {
    write_imagef(dst, at, (float4)(0.0f, 0.0f, 0.0f, 1.0f));
    return;
  }
  int2 msz = convert_int2(vload2(0, n + 35));
  float2 size = vload2(0, n + 37), bs = vload2(0, n + 33);
  float3 ga, gb;
  fusion_gains(maps, uv, msz, &ga, &gb);
  uv.y = fma(uv.y, (float)msz.y - 1.0f, 0.5f) * native_recip((float)msz.y);
  uv.x = fma(0.5f, native_recip((float)msz.x), uv.x);
  Tap t = tap(uv, msz);
  float4 f = lerp4(maps, t, msz.y);
  float la = lerp1(maps, t, (int2)(0, 4 * msz.y)), ra = 1.0f - la, alpha = la;
  float3 a = fused(box3(src, f.xy, size, bs), ga), b = fused(box3(src, f.zw, size, bs), gb);
  if (fmax(la, ra) > 0.0f) alpha = la * native_recip(la + ra);
  float3 v = fma((float3)(alpha), a - b, b);
  write_imagef(dst, at, (float4)(rt_unorm8(v) / 255.0f, 1.0f));
}
