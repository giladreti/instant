/* From the video engine's pictures (NV12, or P010 with DEEP) to memory with each plane by itself, as ffmpeg gives them. first: where the plane begins, in samples; second: that of v. A work item makes four */
constant sampler_t PIX = CLK_NORMALIZED_COORDS_FALSE | CLK_ADDRESS_CLAMP_TO_EDGE | CLK_FILTER_NEAREST;
#if DEEP
typedef ushort4 four;
#define SAMPLE(v) (convert_ushort4_rte((v) * 65535.0f) >> (ushort4)(6))
#else
typedef uchar4 four;
#define SAMPLE(v) convert_uchar4_rte((v) * 255.0f)
#endif
kernel void luma(global four *dst, read_only image2d_t im, uint first) {
  int2 g = (int2)(get_global_id(0), get_global_id(1)), p = g * (int2)(4, 1);
#define AT(k) read_imagef(im, PIX, p + (int2)(k, 0))
  dst[first / 4 + g.y * get_global_size(0) + g.x] = SAMPLE((float4)(AT(0).x, AT(1).x, AT(2).x, AT(3).x));
}
kernel void chroma(global four *dst, read_only image2d_t im, uint first, uint second) {
  int2 g = (int2)(get_global_id(0), get_global_id(1)), p = g * (int2)(4, 1);
  float4 a = (float4)(AT(0).xy, AT(1).xy), b = (float4)(AT(2).xy, AT(3).xy);
  uint at = g.y * get_global_size(0) + g.x;
  dst[first / 4 + at] = SAMPLE((float4)(a.xz, b.xz));
  dst[second / 4 + at] = SAMPLE((float4)(a.yw, b.yw));
}
