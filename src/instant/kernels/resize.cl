/* cv::resize, bilinear, as the SDK's OpenCV does it on the CPU; comes after mesa.cl */
/* a / b as a CPU rounds it */
float quotient(float a, float b) { float q = a / b; return fma(fma(-q, b, a), native_recip(b), q); }

/* cv::resize, bilinear, from s pixels to d: the four for pixel p, and the weights of the second column and row. Beyond the
 * middle of the last column its weight is dropped; a row there is taken twice, each with its weight. */
typedef struct { int2 a, b; float2 w; } Four;
Four four(int2 p, int2 s, int2 d) {
  int2 t = (2 * p + 1) * s - d, i = select(t / (2 * d), (int2)(-1), t < 0);
  Four r = {clamp(i, 0, s - 1), clamp(i + 1, 0, s - 1), {0.0f, quotient((float)t.y, (float)(2 * d.y)) - (float)i.y}};
  if (r.a.x == i.x && r.b.x > i.x) r.w.x = quotient((float)t.x, (float)(2 * d.x)) - (float)i.x;
  return r;
}
/* v: the values at a, right of it, below it, and at b */
int blend(Four f, int4 v) {
  int2 w = convert_int2_rte(f.w * 2048.0f), u = convert_int2_rte((1.0f - f.w) * 2048.0f);
  int a = v.x * u.x + v.y * w.x, b = v.z * u.x + v.w * w.x;
  return (((u.y * (a >> 4)) >> 16) + ((w.y * (b >> 4)) >> 16) + 2) >> 2;
}

/* The same for float numbers, for which OpenCV uses Intel's IPP. instant/resize.py gives the places and the weights. IPP takes four
 * columns at a time with fused operations; the columns left over are worked out without, except in the first and last rows. */
typedef struct { int2 a, b; float2 w; bool fused; } Place;
Place place(int2 p, int2 n) {
  int2 i = (int2)(COLUMN[p.x], ROW[p.y]);
  bool tail = p.x >= TAIL_FROM && p.x < TAIL_TO, inner = i.y >= 0 && i.y < n.y - 1;
  Place r = {clamp(i, 0, n - 1), clamp(i + 1, 0, n - 1), {COLUMN_W[p.x], ROW_W[p.y]}, !(tail && inner)};
  return r;
}
float between(float a, float b, float w, bool fused) { return fused ? fma(b - a, w, a) : a + (b - a) * w; }
/* v: the values at a, right of it, below it, and at b */
float blend_float(Place f, float4 v) { return between(between(v.x, v.y, f.w.x, f.fused), between(v.z, v.w, f.w.x, f.fused), f.w.y, f.fused); }
