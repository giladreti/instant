/* Which of the ready-made builds this processor can run: 4 with AVX-512, 3 with AVX2, 1 any (x86-64-v4, -v3, the baseline). By hand, as zig's __builtin_cpu_supports always says no */
#include <cpuid.h>

int level(void) {
  unsigned a, b, c, d, most, low, high;
  most = __get_cpuid_max(0, 0);
  if (most < 7 || __get_cpuid_max(0x80000000, 0) < 0x80000001) return 1;
  __cpuid(1, a, b, c, d);
  unsigned one = 1u << 12 | 1u << 22 | 1u << 27 | 1u << 28 | 1u << 29;              /* FMA, MOVBE, OSXSAVE, AVX, F16C */
  if ((c & one) != one) return 1;
  __asm__("xgetbv" : "=a"(low), "=d"(high) : "c"(0));                               /* what the system keeps when it changes from one program to another */
  __cpuid(0x80000001, a, b, c, d);
  int lzcnt = c >> 5 & 1;
  __cpuid_count(7, 0, a, b, c, d);
  unsigned three = 1u << 3 | 1u << 5 | 1u << 8, four = 1u << 16 | 1u << 17 | 1u << 28 | 1u << 30 | 1u << 31;       /* BMI1, AVX2, BMI2; AVX-512 F, DQ, CD, BW, VL */
  if (!lzcnt || (low & 6) != 6 || (b & three) != three) return 1;
  return (low & 0xe6) == 0xe6 && (b & four) == four ? 4 : 3;
}
