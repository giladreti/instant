/* ffmpeg's tmix for our own process, to the same whole numbers: the mean of this picture and those before it. enhance.py defines MEMORY, PICTURES and SUM */
constant sampler_t PIX = CLK_NORMALIZED_COORDS_FALSE | CLK_ADDRESS_CLAMP_TO_EDGE | CLK_FILTER_NEAREST;
#define CODES(im) convert_uint4(rint(read_imagef(im, PIX, p) * 65535.0f))
kernel void mean(write_only image2d_t dst, PICTURES) {
  int2 p = (int2)(get_global_id(0), get_global_id(1));
  write_imagef(dst, p, convert_float4((SUM + MEMORY / 2) / MEMORY) / 65535.0f);
}
