/* Our own defringe, after instant/defringe.py (docs/own/defringe.md). Not the SDK's.
 * The including program defines TEN (10 bits, kept in the high bits of 16, and not 8), STRENGTH and W, the picture's width.
 * Pictures between the passes are as fine as the output's, so sums that need more take two channels. */
constant sampler_t PIX = CLK_NORMALIZED_COORDS_FALSE | CLK_ADDRESS_CLAMP_TO_EDGE | CLK_FILTER_NEAREST;
#define BINS 8                                  /* of brightness */
#define CELL 8                                  /* pixels of the small picture to a side of a cell */
#define PI 3.14159265f

int around(int x, int n) { return (x % n + n) % n; }
float luma(float3 c) { return dot(c, (float3)(0.2126f, 0.7152f, 0.0722f)); }
float2 chroma(float3 c) { float y = luma(c); return (float2)((c.z - y) / 1.8556f, (c.x - y) / 1.5748f); }

/* How much a pixel is blown out light, sky or sun. A bright shirt or a face is not. */
float white(float3 c) { return smoothstep(0.85f, 0.95f, luma(c)) * smoothstep(0.6f, 0.8f, fmin(c.x, fmin(c.y, c.z))); }

/* Sideways steps are longer away from the equator, where the picture is stretched */
float stretch(int y, int h) { return fmin(1.0f / sin(PI * ((float)y + 0.5f) / (float)h), 6.0f); }

float2 split(float v) { float i = floor(clamp(v, 0.0f, 1.0f) * 65025.0f + 0.5f), a = floor(i / 255.0f); return (float2)(a, i - 255.0f * a) / 255.0f; }
float joined(float2 v) { return (rint(v.x * 255.0f) * 255.0f + rint(v.y * 255.0f)) / 65025.0f; }

/* A quarter of the size: the picture's own pixels, and in alpha the share of white light */
kernel void small(write_only image2d_t dst, unsigned int frame, read_only image2d_t rgb) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  float s = 0.0f;
  for (int j = 0; j < 4; j++) for (int i = 0; i < 4; i++) s += white(read_imagef(rgb, PIX, 4 * p + (int2)(i, j)).xyz);
  write_imagef(dst, p, (float4)(read_imagef(rgb, PIX, 4 * p + 1).xyz, s / 16.0f));
}

/* The light around each pixel, as far as fringes reach */
#define REACH (W / 960.0f)                      /* sigma in small pixels, 1.5 degrees */
kernel void light_across(write_only image2d_t dst, unsigned int frame, read_only image2d_t im) {
  int2 p = (int2)(get_global_id(0), get_global_id(1)), n = get_image_dim(im);
  float s = 0.0f, t = 0.0f, wide = REACH * stretch(p.y, n.y);
  int r = (int)ceil(2.5f * wide);
  for (int i = -r; i <= r; i++) { float w = exp(-0.5f * i * i / (wide * wide)); s += w * read_imagef(im, PIX, (int2)(around(p.x + i, n.x), p.y)).w; t += w; }
  write_imagef(dst, p, (float4)(split(s / t), 0.0f, 1.0f));
}
kernel void light_down(write_only image2d_t dst, unsigned int frame, read_only image2d_t im) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  float s = 0.0f, t = 0.0f;
  int r = (int)ceil(2.5f * REACH);
  for (int i = -r; i <= r; i++) { float w = exp(-0.5f * i * i / (REACH * REACH)); s += w * joined(read_imagef(im, PIX, p + (int2)(0, i)).xy); t += w; }
  write_imagef(dst, p, (float4)(split(s / t), 0.0f, 1.0f));
}

/* Colours that have no light near them, by place and brightness. A cell has two pixels, side by side: the sums of both colour
 * differences, and of the weights. Rows of the picture: one block of cells for each brightness. */
float4 cell(read_only image2d_t im, int2 p) {
  float4 a = read_imagef(im, PIX, (int2)(2 * p.x, p.y)), b = read_imagef(im, PIX, (int2)(2 * p.x + 1, p.y));
  float w = joined(b.xy);
  return (float4)(joined(a.xy) - 0.5f * w, joined(a.zw) - 0.5f * w, w, 0.0f);
}
float4 packed(float4 s, int second) {
  return second ? (float4)(split(s.z), 0.0f, 1.0f) : (float4)(split(s.x + 0.5f * s.z), split(s.y + 0.5f * s.z));
}
kernel void gather(write_only image2d_t dst, unsigned int frame, read_only image2d_t im, read_only image2d_t light) {
  int2 p = (int2)(get_global_id(0), get_global_id(1)), n = get_image_dim(im);
  int rows = get_global_size(1) / BINS, bin = p.y / rows;
  int2 c = (int2)(p.x / 2, p.y % rows) * CELL;
  float4 s = 0.0f;
  for (int j = 0; j < CELL; j++) for (int i = 0; i < CELL; i++) {
    int2 q = c + (int2)(i, j);
    if (q.x >= n.x || q.y >= n.y) continue;
    float4 v = read_imagef(im, PIX, q);
    float w = fmax(1.0f - fabs(luma(v.xyz) * (BINS - 1) - (float)bin), 0.0f);
    if (w == 0.0f) continue;
    float far = 1.0f - smoothstep(0.0f, 0.06f, joined(read_imagef(light, PIX, q).xy));
    w *= far * far * (1.0f - v.w);
    s += w * (float4)(chroma(v.xyz), 1.0f, 0.0f);
  }
  write_imagef(dst, p, packed(s / (CELL * CELL), p.x & 1));
}
#define FADE 2.5f                               /* cells: the nearest count most, and where there are none, those up to 16 away */
kernel void grid_across(write_only image2d_t dst, unsigned int frame, read_only image2d_t im) {
  int2 p = (int2)(get_global_id(0), get_global_id(1)), n = get_image_dim(im);
  float wide = FADE * stretch(p.y % (n.y / BINS), n.y / BINS), t = 0.0f;
  float4 s = 0.0f;
  int r = (int)ceil(16.0f / FADE * wide);
  for (int i = -r; i <= r; i++) { float w = exp(-fabs((float)i) / wide); s += w * cell(im, (int2)(around(p.x / 2 + i, n.x / 2), p.y)); t += w; }
  write_imagef(dst, p, packed(s / t, p.x & 1));
}
kernel void grid_down(write_only image2d_t dst, unsigned int frame, read_only image2d_t im) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  int rows = get_global_size(1) / BINS, bin = p.y / rows, y = p.y % rows;
  float4 s = 0.0f;
  float t = 0.0f;
  for (int i = -16; i <= 16; i++) {
    float w = exp(-fabs((float)i) / FADE);
    for (int b = max(bin - 1, 0); b <= min(bin + 1, BINS - 1); b++)
      s += w * (b == bin ? 1.0f : 0.1f) * cell(im, (int2)(p.x / 2, b * rows + clamp(y + i, 0, rows - 1)));
    t += w;
  }
  write_imagef(dst, p, packed(s / (1.2f * t), p.x & 1));
}

/* Between the centres of the four pixels around: im(x, y) for the small light picture */
float light_at(read_only image2d_t im, float2 at) {
  int2 n = get_image_dim(im), i = convert_int2(floor(at)); float2 f = at - floor(at);
  int x0 = around(i.x, n.x), x1 = around(i.x + 1, n.x);
  return mix(mix(joined(read_imagef(im, PIX, (int2)(x0, i.y)).xy), joined(read_imagef(im, PIX, (int2)(x1, i.y)).xy), f.x),
             mix(joined(read_imagef(im, PIX, (int2)(x0, i.y + 1)).xy), joined(read_imagef(im, PIX, (int2)(x1, i.y + 1)).xy), f.x), f.y);
}
float4 grid_at(read_only image2d_t im, float2 at, float y) {
  int2 n = get_image_dim(im); n.x /= 2; n.y /= BINS;
  int2 i = convert_int2(floor(at)); float2 f = at - floor(at);
  float z = clamp(y, 0.0f, 1.0f) * (BINS - 1); int b = min((int)z, BINS - 2); z -= b;
  float4 s = 0.0f;
  for (int k = 0; k < 8; k++) {
    int3 o = (int3)(k & 1, k >> 1 & 1, k >> 2);
    float w = (o.x ? f.x : 1.0f - f.x) * (o.y ? f.y : 1.0f - f.y) * (o.z ? z : 1.0f - z);
    s += w * cell(im, (int2)(around(i.x + o.x, n.x), (b + o.z) * n.y + clamp(i.y + o.y, 0, n.y - 1)));
  }
  return s;
}

/* 0 for the blue of a sky, 1 from violet on */
float violetness(float2 c) { return c.x > 0.0f ? smoothstep(-0.6f, -0.3f, c.y / c.x) : 0.0f; }

kernel void defringe(write_only image2d_t dst, unsigned int frame, read_only image2d_t rgb, read_only image2d_t light, read_only image2d_t grid) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  float4 in = read_imagef(rgb, PIX, p);
  float3 c = in.xyz;
  float2 at = convert_float2(p) + 0.5f;
  float near = light_at(light, at / 4.0f - 0.5f);
  float4 g = grid_at(grid, at / (4.0f * CELL) - 0.5f, luma(c));
  /* What the colour would be: as the same brightness has it further from the light, and where that is not known, near grey.
   * Never past grey, to yellow or red; a quarter of the blue stays, which keeps a wrong guess from looking green. */
  float y = luma(c), known = g.z / (g.z + 2e-3f);
  float2 is = chroma(c);
  float2 seen = g.xy / (g.z + 1e-5f);
  float violet = violetness(is);
  float2 ought = mix(0.4f * is, seen, known * (1.0f - 0.7f * violet * (1.0f - violetness(seen))));
  ought.x = fmax(ought.x, 0.25f * is.x);
  ought.y = fmin(ought.y, is.y > 0.0f ? is.y * fmin(ought.x / fmax(is.x, 1e-3f), 1.0f) : 0.4f * is.y);      /* leaves next to something red stay green */
  float2 more = is - ought;
  float size = length(more) + 1e-6f;
  float hue = smoothstep(0.3f, 0.7f, more.x / size) * (1.0f - smoothstep(0.4f, 0.8f, is.y / fmax(is.x, 1e-3f)));     /* blue to violet, not magenta */
  float most = 2.0f * STRENGTH * near * smoothstep(0.1f, 0.35f, y);              /* light can only spill so much, and brightens what it spills on */
  most *= mix(1.0f - smoothstep(0.5f, 0.68f, y), 1.0f - smoothstep(0.68f, 0.85f, y), violet);        /* brighter things may be sky or cloud */
  float take = hue * most * (1.0f - exp(-size / (most + 1e-6f))) / size * (1.0f - white(c));
  float2 d = -take * more;
  float3 o = c + (float3)(1.5748f * d.y, -0.1873f * d.x - 0.4681f * d.y, 1.8556f * d.x);
#if TEN
  o = rint(clamp(o, 0.0f, 1.0f) * 65535.0f / 64.0f) * 64.0f / 65535.0f;
#endif
  write_imagef(dst, p, (float4)(o, in.w));
}
