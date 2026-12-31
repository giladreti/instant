/* From RGB to the first yuv picture of a video export, see export.cl, for kernels that have the colours in hand and need no picture between. TEN: it has 10 bits. Needs mesa.cl and RGB2YUV1 */
float to_yuv8(float4 c, constant float *q) {
  return fma(c.z, q[2], fma(c.x, q[0], fma(c.y, q[1], q[3])));
}

float to_yuv10(float4 c, constant float *q) {
  return fma(c.x, q[0], fma(c.y, q[1], fma(c.z, q[2], q[3])));
}

/* k / 255, correctly rounded, as the GPU's sampler gives it */
float3 unorm8(float3 k) {
  float3 c = k * (1.0f / 255.0f);
  return fma(fma(-c, 255.0f, k), 1.0f / 255.0f, c);
}

/* What a pass stores for a pixel, whole numbers up to 255, or 1023 if it is `deep`, as the pass to yuv has it */
float4 opened(float3 k, int deep) {
#if TEN
  return unorm10((float4)(deep ? k : rt_unorm10(unorm8(k)), 0.0f));
#else
  return (float4)(unorm8(k), 0.0f);
#endif
}

#if TEN
#define TO1(c, q) ((float)((uint)(clamp(to_yuv10(c, q), 0.0f, 1.0f) * 1023.0f + 0.5f) << 6) / 65535.0f)
#else
#define TO1(c, q) (rt_unorm8((float3)(to_yuv8(c, q))).x / 255.0f)
#endif
/* Two by two pixels: number c of them. The chroma, u and v side by side, is that of the lower left one */
void pack_four(write_only image2d_t luma, write_only image2d_t chroma, int2 c, const float4 *s) {
  for (int i = 0; i < 4; i++) write_imagef(luma, 2 * c + (int2)(i & 1, i >> 1), (float4)(TO1(s[i], RGB2YUV1)));
  write_imagef(chroma, c, (float4)(TO1(s[2], RGB2YUV1 + 4), TO1(s[2], RGB2YUV1 + 8), 0.0f, 1.0f));
}
