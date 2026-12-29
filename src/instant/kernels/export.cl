/* Video export. The SDK does not encode the stitched picture itself: it turns it into 4:2:0 YUV (once), draws that back
 * to 8 bit RGB, and turns this into the 4:2:0 YUV that the encoder gets.
 * A picture in YUV is one grey image, 3/2 the height: the luma, and below it u (left half) and v (right half). The last one has u and v one after the other
 * instead, as they are in a file.
 * The including program defines TEN (the first two steps have 10 bits), TEN_OUT (all of them have), TEN_BACK (the picture from YUV has), and the constants RGB2YUV1, RGB2YUV2 (rows y, u, v
 * with their offsets) and YUV2RGB (the matrix, then the chroma offset). */
constant sampler_t MID = CLK_NORMALIZED_COORDS_FALSE | CLK_ADDRESS_CLAMP_TO_EDGE | CLK_FILTER_LINEAR;

/* The pixel a sample of the YUV picture is made from (chroma: the lower left one of its four), and its row in the matrix. */
int3 yuv_source(int2 p, int2 size) {
  if (p.y < size.y) return (int3)(p, 0);
  int half_w = size.x / 2, v = p.x >= half_w;
  return (int3)(2 * (p.x - v * half_w), 2 * (p.y - size.y) + 1, 1 + v);
}

/* The same for the last picture */
int3 file_source(int2 p, int2 size) {
  if (p.y < size.y) return (int3)(p, 0);
  int half_w = size.x / 2, n = half_w * (size.y / 2), i = (p.y - size.y) * size.x + p.x, v = i >= n;
  i -= v * n;
  return (int3)(2 * (i % half_w), 2 * (i / half_w) + 1, 1 + v);
}

float to_yuv8(float4 c, constant float *q) {
  return fma(c.z, q[2], fma(c.x, q[0], fma(c.y, q[1], q[3])));
}

float to_yuv10(float4 c, constant float *q) {
  return fma(c.x, q[0], fma(c.y, q[1], fma(c.z, q[2], q[3])));
}

#if TEN
uint yuv10(int3 s, read_only image2d_t rgb, constant float *q) {
  float4 c = read_imagef(rgb, PIX, s.xy);
  if (get_image_channel_data_type(rgb) == CLK_UNORM_INT8) c.xyz = rt_unorm10(c.xyz);      /* after a pass, see render.py */
  else c = rint(c * 65535.0f / 64.0f);      /* 10 bits in the high bits of 16 */
  c = unorm10(c);
  return (uint)(clamp(to_yuv10(c, q + 4 * s.z), 0.0f, 1.0f) * 1023.0f + 0.5f);
}
#endif

/* `main` only gives the output its format (grey); `rgb` is the picture, the top row first. */
kernel void pack1(write_only image2d_t dst, unsigned int frame, read_only image2d_t main, read_only image2d_t rgb) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
#if TEN
  write_imagef(dst, p, (float4)((float)(yuv10(yuv_source(p, get_image_dim(rgb)), rgb, RGB2YUV1) << 6) / 65535.0f));
#else
  int3 s = yuv_source(p, get_image_dim(rgb));
  write_imagef(dst, p, (float4)(rt_unorm8((float3)(to_yuv8(read_imagef(rgb, PIX, s.xy), RGB2YUV1 + 4 * s.z))).x / 255.0f));
#endif
}

#if TEN_OUT
/* The last pass of a 10 bit export */
kernel void pack10(write_only image2d_t dst, unsigned int frame, read_only image2d_t main, read_only image2d_t rgb) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  write_imagef(dst, p, (float4)((float)yuv10(file_source(p, get_image_dim(rgb)), rgb, RGB2YUV2) / 65535.0f));
}
#endif

kernel void pack2(write_only image2d_t dst, unsigned int frame, read_only image2d_t main, read_only image2d_t rgb) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  int3 s = file_source(p, get_image_dim(rgb));
  write_imagef(dst, p, (float4)(rt_unorm8((float3)(to_yuv8(read_imagef(rgb, PIX, s.xy), RGB2YUV2 + 4 * s.z))).x / 255.0f));
}

/* `main` gives the format (rgba) */
kernel void unpack(write_only image2d_t dst, unsigned int frame, read_only image2d_t main, read_only image2d_t yuv) {
  int2 p = (int2)(get_global_id(0), get_global_id(1)), size = (int2)(get_global_size(0), get_global_size(1)), h2 = size / 2;
  constant float *m = YUV2RGB;
  /* between chroma samples, but not beyond the edge of their plane */
  float2 c = clamp((convert_float2(p) + 0.5f) * 0.5f, (float2)(0.5f), convert_float2(h2) - 0.5f) + (float2)(0.0f, (float)size.y);
  float y = read_imagef(yuv, PIX, p).x, u = read_imagef(yuv, MID, c).x - m[16], v = read_imagef(yuv, MID, c + (float2)((float)h2.x, 0.0f)).x - m[16];
  float3 r;
  r.x = fma(m[8], v, fma(m[0], y, fma(m[4], u, m[12])));
  r.y = fma(m[9], v, fma(m[1], y, fma(m[5], u, m[13])));
  r.z = fma(m[10], v, fma(m[2], y, fma(m[6], u, m[14])));
#if TEN_BACK
  write_imagef(dst, p, (float4)(rt_unorm10(r) * 64.0f / 65535.0f, 1.0f));
#else
  write_imagef(dst, p, (float4)(rt_unorm8(clamp(r, 0.0f, 1.0f)) / 255.0f, 1.0f));
#endif
}
