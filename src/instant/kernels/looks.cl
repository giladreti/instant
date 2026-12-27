/* The looks of instant/looks.py, behind enhance.cl, whose smooth copy they use. LOOK_...: the values of the look. */

/* The power that opens dark surroundings and holds back bright ones; black and white stay */
float opened(float around) {
  float dark = clamp(1 - around / 0.55f, 0.0f, 1.0f), bright = clamp((around - 0.45f) / 0.55f, 0.0f, 1.0f);
  return exp2(LOOK_HIGHLIGHTS * bright * bright - LOOK_SHADOWS * dark * dark);
}

kernel void look(write_only image2d_t dst, unsigned int frame, read_only image2d_t rgb, read_only image2d_t fits, read_only image2d_t small) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  float2 at = (convert_float2(p) + 0.5f) / convert_float2(get_image_dim(rgb)), ab = soft(fits, at).xy;
  float3 c = read_imagef(rgb, PIX, p).xyz, calm = soft(small, at).xyz, v;
  float y = luma(c), base = clamp(ab.x * y + ab.y, 0.0f, 1.0f), detail = y - base;
  float fine = y - luma(calm), more = detail - fine * (1 - smoothstep(0.02f, 0.1f, fabs(fine)));      /* what the small copy lacks may be noise, unless it is strong */
  float paint = (high(calm) - low(calm)) / max(high(calm), 1e-3f), even = 1 - smoothstep(0.02f, 0.3f, ab.x);
  more *= (1 - 0.8f * even) * (1 - 0.6f * skin(calm) * smoothstep(0.1f, 0.2f, paint));                 /* no blotches in clear skies, no wrinkles */
  more *= 1 - 0.85f * smoothstep(0.6f, 0.85f, ab.x);                          /* no glow along hard edges, such as a ridge before the sky */
  float t = y + LOOK_DETAIL * more / (1 + 6 * fabs(more)) * 4 * base * (1 - base);
  t = powr(clamp(t, 0.0f, 1.0f), opened(base));
  t = mix(t, t * t * (3 - 2 * t), LOOK_CONTRAST);
  if (LOOK_GREY) v = t;
  else {
    float full = (high(c) - low(c)) / max(high(c), 1e-3f);
    v = mix(c + (t - y), c * (t / max(y, 1e-3f)), 0.7f);                       /* times alone makes shadows garish, plus alone grey */
    float grey = luma(v);
    v = grey + (v - grey) * (1 + LOOK_COLOUR * (1 - full) * (1 - 0.5f * skin(c)) * smoothstep(0.02f, 0.15f, full));
    grey = luma(v);
    float over = max(max((high(v) - 1) / max(high(v) - grey, 1e-4f), -low(v) / max(grey - low(v), 1e-4f)), 0.0f);
    v = mix(v, (float3)(clamp(grey, 0.0f, 1.0f)), min(over, 1.0f));          /* back into range by losing colour, not by changing hue */
  }
  write_imagef(dst, p, (float4)(LOOK_STRENGTH < 1 ? mix(c, v, LOOK_STRENGTH) : v, 1.0f));
}
