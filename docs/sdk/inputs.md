# Inputs: metadata, decoding, colour matrix

Part of [what the SDK does](README.md); step numbers are those of the overview.

## 1, 2 and 10. Inputs of the draw call

- Offset: `offset_v6` (field 111), else v3, v2, v1. The window crop (field 27) moves each centre by half the size difference
  and replaces the lens size.
- Limited range 10 bit uses 1023/876 for luma and 1023/896 for chroma, and all colours are multiplied by 64 because the samples sit in
  the low bits of a 16 bit texture. The BT.709 matrix is the rounded 1.5748, -0.1873, -0.4681, 1.8556.
- Box size: int(source width x 2 / output width); 2 or less means a plain bilinear sample.
- Mesh: 200x100 quads for X3 to X6 when the height or twice the width of a track is above 5759, else 100x50.
