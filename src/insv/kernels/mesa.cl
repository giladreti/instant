/* GLSL built-ins as Mesa lowers them.
 *
 * The SDK renders with GLSL.  acos() and atan() there are polynomials, not the correctly rounded
 * OpenCL built-ins, and the difference (up to 1e-4 rad) moves pixels.  sin() and cos() are the
 * GPU's own instruction in both languages (native_*).  Contraction is off and every fused
 * multiply-add is written out, in the order of the compiled shader.
 */
#pragma OPENCL FP_CONTRACT OFF
#define PI_F 3.1415927410125732421875f
#define PI_2_F 1.57079637050628662109375f

float gl_acos(float x) {
  float a = fabs(x);
  float s = a > 0.0f ? copysign(1.0f, x) : copysign(0.0f, x);
  float e = fma(a, fma(a, 0.08132463f + a * -0.02363318f, -0.21460181474685669f), PI_2_F);
  float r = fma(-native_sqrt(1.0f - a), e, PI_2_F);
  return fma(-s, r, PI_2_F);
}

float gl_atan2(float y, float x) {
  bool flip = 0.0f >= x;
  float s = flip ? fabs(x) : y, t = flip ? y : fabs(x);
  float rt = native_recip(t);
  float tn = fabs(x) == fabs(y) ? 1.0f : fabs(s) * fabs(rt);
  bool low = 1.0f >= tn;
  float r = low ? tn : native_recip(tn), r2 = r * r;
  float p = fma(-0.0121323213173444f, r2, 0.0536813784310406f);
  p = fma(p, r2, -0.1173503194786851f);
  p = fma(p, r2, 0.1938924977115610f);
  p = fma(p, r2, -0.3326756418091246f);
  p = fma(p, r2, 0.9999793128310355f);
  float arc = fabs(fma(r, p, low ? 0.0f : -PI_2_F));
  arc = fma(flip ? 1.0f : 0.0f, PI_2_F, arc);
  return fmin(y, rt) < 0.0f ? -arc : arc;
}

/* What the GPU stores for a float written to an 8-bit render target.  The blender first drops the
 * value to a short fixed-point form (2^-15 steps in [0.5, 1), half that for each octave below, never
 * finer than 2^-18) and then rounds half up; measured per level against the SDK's framebuffer. */
float3 rt_unorm8(float3 v) {
  v = clamp(v, 0.0f, 1.0f);
  float3 k = select(select(select((float3)(262144.0f), (float3)(131072.0f), v >= 0.125f),
                           (float3)(65536.0f), v >= 0.25f), (float3)(32768.0f), v >= 0.5f);
  return floor(floor(v * k) / k * 255.0f + 0.5f);
}

/* The same for a 10 bit render target: below 1/8 the short form is rounded, not cut (multiples of 2^-17).
 * 1023 = 1024 - 1, so k * 1023 / 2^n is exact in integers. */
float3 rt_unorm10(float3 v) {
  v = clamp(v, 0.0f, 1.0f);
  float3 k = select(select((float3)(131072.0f), (float3)(65536.0f), v >= 0.25f), (float3)(32768.0f), v >= 0.5f);
  uint3 n = convert_uint3(floor(fma(v, k, select((float3)(0.5f), (float3)(0.0f), v >= 0.125f)))), d = convert_uint3(k);
  return convert_float3((n * 1023 + d / 2) / d);
}

/* k / 1023, correctly rounded, as the GPU's sampler gives it; OpenCL's own division may be one bit off */
float4 unorm10(float4 k) {
  float4 q = k * (1.0f / 1023.0f);
  return fma(fma(-q, 1023.0f, k), 1.0f / 1023.0f, q);
}
