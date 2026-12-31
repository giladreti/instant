/* Comes after defringe_own.cl and pack.cl: defringe_near and pack_near in one, as a picture between them takes longer than either. DEEP: what comes in has 10 bits */
kernel void defringe_pack(write_only image2d_t luma, write_only image2d_t chroma, read_only image2d_t rgb, read_only image2d_t light, read_only image2d_t grid) {
  int2 c = (int2)(get_global_id(0), get_global_id(1));
  float4 s[4];
  for (int i = 0; i < 4; i++) {
    float3 v = defringed(2 * c + (int2)(i & 1, i >> 1), rgb, light, grid).xyz;
#if DEEP
    s[i] = opened(rint(v * 65535.0f / 64.0f), 1);
#else
    s[i] = opened(rt_unorm8(v), 0);                  /* write_imagef stores the same: tests/test_own_kernels.py */
#endif
  }
  pack_four(luma, chroma, c, s);
}
