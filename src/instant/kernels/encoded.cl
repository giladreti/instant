/* The way back of decoded.cl: from memory with a picture as it lies in a file, y, u and v one after the other, to one of the chip's (NV12, or P010 with DEEP). A work item makes four samples across */
#if DEEP
typedef ushort4 four;
#define VALUE(v) (convert_float4((v) << (ushort4)(6)) / 65535.0f)
#else
typedef uchar4 four;
#define VALUE(v) (convert_float4(v) / 255.0f)
#endif
kernel void luma(write_only image2d_t im, global const four *src) {
  int2 g = (int2)(get_global_id(0), get_global_id(1)), p = g * (int2)(4, 1);
  float4 v = VALUE(src[g.y * get_global_size(0) + g.x]);
  write_imagef(im, p, (float4)(v.x)); write_imagef(im, p + (int2)(1, 0), (float4)(v.y)); write_imagef(im, p + (int2)(2, 0), (float4)(v.z)); write_imagef(im, p + (int2)(3, 0), (float4)(v.w));
}
/* first, second: where u and v begin, in samples */
kernel void chroma(write_only image2d_t im, global const four *src, uint first, uint second) {
  int2 g = (int2)(get_global_id(0), get_global_id(1)), p = g * (int2)(4, 1);
  uint at = g.y * get_global_size(0) + g.x;
  float4 u = VALUE(src[first / 4 + at]), v = VALUE(src[second / 4 + at]);
  write_imagef(im, p, (float4)(u.x, v.x, 0, 1)); write_imagef(im, p + (int2)(1, 0), (float4)(u.y, v.y, 0, 1));
  write_imagef(im, p + (int2)(2, 0), (float4)(u.z, v.z, 0, 1)); write_imagef(im, p + (int2)(3, 0), (float4)(u.w, v.w, 0, 1));
}
