/* Automatic enhancement of our own, after instant/enhance.py; nothing of the SDK's is in it. The including program defines STRENGTH
 * and the values of the style. Pictures are 360 degrees wide and 180 high: columns wrap round, rows count by their area on the sphere.
 * looks.py uses its smooth copy too, and may define FLAT 1 for an ordinary picture and WEIGHTS for another mix of the channels. */
#ifndef FLAT
#define FLAT 0
#endif
#ifndef WEIGHTS
#define WEIGHTS 0.2126f, 0.7152f, 0.0722f
#endif
constant sampler_t PIX = CLK_NORMALIZED_COORDS_FALSE | CLK_ADDRESS_CLAMP_TO_EDGE | CLK_FILTER_NEAREST;
constant sampler_t SOFT = CLK_NORMALIZED_COORDS_TRUE | CLK_ADDRESS_REPEAT | CLK_FILTER_LINEAR;
#define LEVELS 256
#define RADIUS 16                         /* rows of the small picture, 11 degrees */
#define EDGE 0.01f                        /* a contrast of 0.1 and more counts as an edge */

float luma(float3 c) { return dot(c, (float3)(WEIGHTS)); }
float high(float3 c) { return max(c.x, max(c.y, c.z)); }
float low(float3 c) { return min(c.x, min(c.y, c.z)); }
float at(int i) { return i / (float)(LEVELS - 1); }
float area(int y, int h) { return FLAT ? 1.0f : sinpi((y + 0.5f) / h); }

/* bilinear; round the sides, but not over the poles */
float4 soft(read_only image2d_t im, float2 p) {
  float edge = 0.5f / get_image_height(im), side = 0.5f / get_image_width(im);
  if (FLAT) p.x = clamp(p.x, side, 1.0f - side);
  return read_imagef(im, SOFT, (float2)(p.x, clamp(p.y, edge, 1.0f - edge)));
}

kernel void shrink(write_only image2d_t dst, unsigned int frame, read_only image2d_t rgb) {
  int2 p = (int2)(get_global_id(0), get_global_id(1)), n;
  float2 size = convert_float2(get_image_dim(dst)), step = convert_float2(get_image_dim(rgb)) / size;
  n = max(convert_int2_rtp(step / 2), 1);                                    /* each sample is the mean of up to four pixels */
  float3 s = 0;
  for (int y = 0; y < n.y; y++)
    for (int x = 0; x < n.x; x++) s += soft(rgb, (convert_float2(p) + (convert_float2((int2)(x, y)) + 0.5f) / convert_float2(n)) / size).xyz;
  write_imagef(dst, p, (float4)(s / (n.x * n.y), 1.0f));
}

/* The same picture with 16 bits, which it gets from `wide` */
kernel void widen(write_only image2d_t dst, unsigned int frame, read_only image2d_t wide, read_only image2d_t small) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  write_imagef(dst, p, read_imagef(small, PIX, p));
}

/* For each level the part of the sphere that is not brighter: by luma and by the brightest channel */
kernel void shares(write_only image2d_t dst, unsigned int frame, read_only image2d_t small) {
  int i = get_global_id(0);
  int2 n = get_image_dim(small);
  float2 s = 0;
  float all = 0;
  for (int y = 0; y < n.y; y += 2) {
    float a = area(y, n.y);
    for (int x = y / 2 & 1; x < n.x; x += 2) {
      float3 c = read_imagef(small, PIX, (int2)(x, y)).xyz;
      s += a * convert_float2((int2)(luma(c) <= at(i) + 1e-4f, high(c) <= at(i) + 1e-4f));
      all += a;
    }
  }
  write_imagef(dst, (int2)(i, get_global_id(1)), (float4)(s / all, 0.0f, 1.0f));
}

/* The level below which a part `share` of the sphere lies */
float level(read_only image2d_t shares, float share, int channel) {
  float before = 0;
  for (int i = 0; i < LEVELS; i++) {
    float4 v = read_imagef(shares, PIX, (int2)(i, 0));
    float now = channel ? v.y : v.x;
    if (now >= share) return at(i) - (i ? (now - share) / max(now - before, 1e-6f) / (LEVELS - 1) : 0.0f);
    before = now;
  }
  return 1.0f;
}

/* One row's nearly grey pixels, neither dark nor blown out: their mean colour times their number, and their number */
kernel void greys(write_only image2d_t dst, unsigned int frame, read_only image2d_t small) {
  int y = get_global_id(0), w = get_image_width(small);
  float4 s = 0;
  for (int x = 0; x < w; x++) {
    float3 c = read_imagef(small, PIX, (int2)(x, y)).xyz;
    float grey = (1 - smoothstep(0.1f, 0.35f, (high(c) - low(c)) / max(high(c), 1e-3f))) * smoothstep(0.08f, 0.2f, luma(c)) * (1 - smoothstep(0.75f, 0.9f, high(c)));
    s += grey * (float4)(c, 1.0f);
  }
  write_imagef(dst, (int2)(y, get_global_id(1)), s / w);
}

/* What to multiply the colours by so that grey things are grey. Only part of the cast goes: more of a blue one, from shade, than of
 * a warm one, which is what a sunset is about. Few grey things: little is changed. The brightness stays. */
float3 balance(read_only image2d_t greys) {
  int n = get_image_width(greys);
  float4 s = 0;
  float all = 0;
  for (int y = 0; y < n; y++) { s += area(y, n) * read_imagef(greys, PIX, (int2)(y, 0)); all += area(y, n); }
  float3 mean = s.xyz / max(s.w, 1e-4f);
  float3 gain = luma(mean) / max(mean, 1e-3f);
  float part = (gain.z < gain.x ? 0.5f : 0.15f) * smoothstep(0.02f, 0.15f, s.w / all);
  gain = clamp(1 + part * (gain - 1), 0.92f, 1.08f);
  return gain / luma(gain);
}

/* The brightness curve for this picture, and in y and z half of what red and blue are multiplied by. Everything it decides is bounded, so that an odd picture changes little */
kernel void curve(write_only image2d_t dst, unsigned int frame, read_only image2d_t shares, read_only image2d_t greys) {
  float x = at(get_global_id(0));
  float black = min(level(shares, 0.005f, 0), 0.05f) * BLACK, white = max(level(shares, 0.995f, 1), 0.85f);
  float middle = clamp((level(shares, 0.25f, 0) + level(shares, 0.5f, 0) + level(shares, 0.75f, 0)) / 3, 0.02f, 0.98f);
  middle = clamp((middle - black) / (white - black), 0.02f, 0.98f);
  float aim = mix(middle, 0.45f, AIM), day = smoothstep(0.03f, 0.2f, middle);   /* night stays night, and its noise hidden */
  float k = mix(1.0f, clamp(middle * (1 - aim) / (aim * (1 - middle)), LEAST, 1.08f), day);
  float dark = day * smoothstep(0.1f, 0.6f, read_imagef(shares, PIX, (int2)(LEVELS * 3 / 10, 0)).x);
  float bright = smoothstep(0.02f, 0.3f, 1 - read_imagef(shares, PIX, (int2)(LEVELS * 9 / 10, 0)).x);
  float v = clamp((x - black) / (white - black), 0.0f, 1.0f);
  v = mix(v / (v + k * (1 - v)), v, smoothstep(0.4f, 0.9f, v));               /* unlike a power, not steep at black; and not for the brightest */
  v += SHADOWS * dark * v * pown(1 - v, 3);                                      /* opens shadows where there are many */
  v -= 0.7f * bright * pown(v, 4) * (1 - v);                                  /* holds back bright skies */
  v += GREYS * day * (1 - smoothstep(0.75f, 0.95f, level(shares, 0.95f, 0))) * pown(v, 3) * (1 - v);   /* grey snow and walls: nothing is really bright */
  v -= CONTRAST * (1 - 0.6f * dark) * sinpi(2 * v) / (2 * M_PI_F) * (v > 0.5f ? 0.4f : 1.0f);     /* less above the middle, so that skies keep their colour */
  write_imagef(dst, (int2)(get_global_id(0), get_global_id(1)), (float4)(v, balance(greys).xz / 2, 1.0f));
}

/* A guided filter (He et al.) of the luma by itself: the smooth picture is x a + b, and keeps its edges, so there are no halos.
 * Columns come closer together towards the poles, so rows are averaged over more of them there. */
float2 across(read_only image2d_t im, int2 p, int first) {
  int2 n = get_image_dim(im);
  int r = min((int)(RADIUS / area(p.y, n.y)), n.x / 4);
  float2 s = 0;
  for (int i = -r; i <= r; i++) {
    float4 c = read_imagef(im, PIX, (int2)(FLAT ? clamp(p.x + i, 0, n.x - 1) : (p.x + i + n.x) % n.x, p.y));
    float y = luma(c.xyz);
    s += first ? (float2)(y, y * y) : c.xy;
  }
  return s / (2 * r + 1);
}

float2 down(read_only image2d_t im, int2 p) {
  int h = get_image_height(im);
  float2 s = 0;
  float all = 0;
  for (int y = max(p.y - RADIUS, 0); y <= min(p.y + RADIUS, h - 1); y++) {
    float a = area(y, h);
    s += a * read_imagef(im, PIX, (int2)(p.x, y)).xy;
    all += a;
  }
  return s / all;
}

kernel void means_across(write_only image2d_t dst, unsigned int frame, read_only image2d_t small) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  write_imagef(dst, p, (float4)(across(small, p, 1), 0.0f, 1.0f));
}

kernel void fit(write_only image2d_t dst, unsigned int frame, read_only image2d_t means) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  float2 m = down(means, p);
  float spread = max(m.y - m.x * m.x, 0.0f), a = spread / (spread + EDGE);
  write_imagef(dst, p, (float4)(a, m.x * (1 - a), 0.0f, 1.0f));
}

kernel void fits_across(write_only image2d_t dst, unsigned int frame, read_only image2d_t fits) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  write_imagef(dst, p, (float4)(across(fits, p, 0), 0.0f, 1.0f));
}

kernel void fits_down(write_only image2d_t dst, unsigned int frame, read_only image2d_t fits) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  write_imagef(dst, p, (float4)(down(fits, p), 0.0f, 1.0f));
}

/* 1 for the hues of skin, 0 far from them; hue in sixths of the circle from red */
float skin(float3 c) {
  float d = max(high(c) - low(c), 1e-4f), hue = c.x >= high(c) ? (c.y - c.z) / d : 3.0f;
  return smoothstep(-0.1f, 0.15f, hue) * (1 - smoothstep(0.7f, 1.0f, hue));
}

/* 1 for blue, from cyan to violet, 0 at green and red */
float sky(float3 c) {
  float d = max(high(c) - low(c), 1e-4f);
  return c.z >= high(c) ? 1.0f : c.x <= low(c) ? clamp((c.z - c.x) / d, 0.0f, 1.0f) : 0.0f;
}

kernel void enhance(write_only image2d_t dst, unsigned int frame, read_only image2d_t rgb, read_only image2d_t curve, read_only image2d_t fits, read_only image2d_t small) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  float3 c = read_imagef(rgb, PIX, p).xyz;
  float2 at = (convert_float2(p) + 0.5f) / convert_float2(get_image_dim(rgb)), ab = soft(fits, at).xy;
  float3 gain = 2 * read_imagef(curve, PIX, (int2)(0, 0)).yyz;
  gain.y = (1 - 0.2126f * gain.x - 0.0722f * gain.z) / 0.7152f;
  float y = luma(c), base = clamp(ab.x * y + ab.y, 0.0f, 1.0f), detail = y - base;
  float node = base * (LEVELS - 1), i = floor(node);
  float t = mix(read_imagef(curve, PIX, (int2)((int)i, 0)).x, read_imagef(curve, PIX, (int2)((int)i + 1, 0)).x, node - i);
  float full = (high(c) - low(c)) / max(high(c), 1e-3f);
  float3 b = c * mix(gain, (float3)(1.0f), max(smoothstep(0.8f, 1.0f, low(c)), smoothstep(0.3f, 0.7f, full)));   /* white stays white, and the sky blue */
  float3 calm = mix(c, soft(small, at).xyz, SMOOTH);                          /* without its finest part, where the noise is */
  float paint = (high(calm) - low(calm)) / max(high(calm), 1e-3f), want;
  if (SMOOTH) {
    float fine = y - luma(calm), more = detail - fine * (1 - smoothstep(0.02f, 0.1f, fabs(fine)));    /* what the small copy lacks counts only if it is strong */
    float cloud = max(sky(calm) * smoothstep(0.1f, 0.3f, paint), more < 0 ? smoothstep(0.4f, 0.65f, base) : 0.0f) * smoothstep(0.3f, 0.45f, base);
    float face = 0.6f * skin(calm) * smoothstep(0.1f, 0.2f, paint);
    more *= smoothstep(0.02f, 0.3f, ab.x) * (1 - GENTLE * max(cloud, face)) / (1 + fabs(more) / 0.12f);   /* no storm in a fair sky, no wrinkles, no outlines */
    want = t + detail + DETAIL * more * 4 * base * (1 - base);
  } else {
    float real = smoothstep(0.01f, 0.04f, fabs(detail));                      /* smaller differences may be noise */
    want = t + detail * (1 + DETAIL * real * 4 * y * (1 - y));
  }
  want = clamp(want, 0.0f, 1.0f);
  want = y + (want - y) * (want > y ? 1 - pown(high(c), 4) : 1 - TOE * pown(1 - y, 12));   /* the closer to blown out, the less brighter; to black, the less darker */

  float3 v = mix(b + (want - y), b * (want / max(y, 1e-3f)), 0.7f);           /* times alone makes shadows garish, plus alone grey */
  float lively = 1 + VIBRANCE * smoothstep(PALE, PALE + 0.13f, paint) * (1 - full) * (1 - 0.7f * skin(c)) * (1 - SKY * sky(c));
  float top = high(v), grey = luma(v);
  v = grey + (v - grey) * lively;
  v *= mix(1.0f, min(top / max(high(v), 1e-3f), 1.0f), smoothstep(0.6f, 0.95f, top));   /* a bright sky gets bluer by getting darker, not by blowing out its blue */
  grey = luma(v);
  float over = max(max((high(v) - 1) / max(high(v) - grey, 1e-4f), -low(v) / max(grey - low(v), 1e-4f)), 0.0f);
  v = mix(v, (float3)(clamp(grey, 0.0f, 1.0f)), min(over, 1.0f));            /* back into range by losing colour, not by changing hue */
  write_imagef(dst, p, (float4)(mix(c, v, STRENGTH), 1.0f));
}
