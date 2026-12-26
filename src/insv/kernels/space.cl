/* The picture from the clip's colour space to BT.709, as TkPixelConvertProgram's shader does it (its uniforms here are defines),
 * in the order of the compiled shader:
 * FROM   ins::TkColorSpace: 1 sRGB, 4 Display P3 (with sRGB's curve), 5 BT.2020 HLG, 8 P3 PQ (which the shader takes for linear)
 * MATRIX between the primaries, column major. HLG is brought down to standard brightness first. */
constant sampler_t PIX = CLK_NORMALIZED_COORDS_FALSE | CLK_ADDRESS_CLAMP_TO_EDGE | CLK_FILTER_NEAREST;
constant float M[9] = MATRIX;

float3 gl_pow(float3 x, float y) { return native_exp2(native_log2(x) * y); }
float3 srgb_linear(float3 x) {
  return select(gl_pow((x + 0.055f) * as_float(0x3f72a76f), 2.4f), x * as_float(0x3d9e8391), x <= 0.04045f);
}
float3 bt709_linear(float3 x) {
  return select(gl_pow((x + 0.099f) * as_float(0x3f68f065), as_float(0x400e38e4)), x * as_float(0x3e638e39), x < 0.081f);
}
float3 linear_bt709(float3 x) {
  return select(fma(1.099f, gl_pow(x, 0.45f), (float3)(-0.099f)), x * 4.5f, x < 0.018f);
}
float3 hlg_linear(float3 x) {
  float3 e = native_exp2(as_float(0x4101139a) * (x - as_float(0x3f0f564f)));
  return select(x * as_float(0x3eaaaaab) * x, (e + as_float(0x3e91c020)) * as_float(0x3daaaaab), x > 0.5f);
}
/* maxLuminance is 1000 */
float3 tone(float3 x) {
  const float gamma = as_float(0x3ed55555), ln2 = as_float(0x3f317218);
  float3 p = gl_pow(max(x, 0.0f), gamma);
  float y = fma(0.2627f, p.x, fma(0.678f, p.y, 0.0593f * p.z));
  float top = 32.0f * native_exp2(native_log2(1000.0f * 0.0001f) * gamma);
  float l = native_log2(fma(top, y, 1.0f)) * native_recip(native_log2(1.0f + top) * ln2), yp = l * ln2, yc;
  if (yp > 0.7399f)
    yc = yp > 0.9909f ? fma(as_float(0x3eb17218), l, 0.5f) : fma(as_float(0xbf4c3d6f) * l + 2.7811f, yp, -0.6302f);
  else
    yc = as_float(0x3f3f1be7) * l;
  float s = (native_exp2(as_float(0x4020a6fb) * yc) - 1.0f) * as_float(0x3e5a0372), k = y > 0.0f ? s * native_recip(1.1f * y) : 0.0f;
  float cb = k * (p.z - y), cr = k * (p.x - y);
  return s + fmin(as_float(0xbd8ae02f) * cr, -0.0f) + (float3)(cr, fma(as_float(0xbec66191), cr, as_float(0xbdb31fde) * cb), cb);
}

kernel void space(write_only image2d_t dst, unsigned int frame, read_only image2d_t im) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  float3 c = read_imagef(im, PIX, p).xyz;
#if TEN_IN                                     /* 10 bits are in the high bits of 16 */
  c = unorm10((float4)(rint(c * 65535.0f / 64.0f), 0.0f)).xyz;
#endif
#if FROM == 5
  c = bt709_linear(tone(hlg_linear(c)));
#elif FROM != 8
  c = srgb_linear(c);
#endif
  float3 r = linear_bt709(fma((float3)(M[6], M[7], M[8]), c.z, fma((float3)(M[0], M[1], M[2]), c.x, (float3)(M[3], M[4], M[5]) * c.y)));
#if TEN
  write_imagef(dst, p, (float4)(rt_unorm10(r) * 64.0f / 65535.0f, 1.0f));
#else
  write_imagef(dst, p, (float4)(rt_unorm8(r) / 255.0f, 1.0f));
#endif
}
