/* blockflow._search in C: the same vectors, see there. Vectors that lost before are not tried again, and a difference is not reckoned further than it can still win. */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#if defined(__SSE2__)
#include <immintrin.h>
#endif

enum { BLOCK = 16, LEVEL_PARAM = 2, NEW = 50, ZERO = 50, BAD_RANGE = 24, TRIED = 64 };
static const int8_t HEX[8][2] = {{-1, -2}, {-2, 0}, {-1, 2}, {1, 2}, {2, 0}, {1, -2}, {-1, -2}, {-2, 0}};
static const int8_t HEX4[16][2] = {{-4, 2}, {-4, 1}, {-4, 0}, {-4, -1}, {-4, -2}, {4, -2}, {4, -1}, {4, 0}, {4, 1}, {4, 2}, {2, 3}, {0, 4}, {-2, 3}, {-2, -3}, {0, -4}, {2, -3}};

typedef struct {
#if defined(__AVX512BW__)
  __m512i own[4];
#elif defined(__AVX2__)
  __m256i own[8];
#else
  const uint8_t *own;
#endif
  const uint8_t *other;              /* the same place in the other picture */
  int64_t w;
  int lowx, highx, lowy, highy;      /* from low up to but not with high */
  int x, y, sad, cost;               /* the best */
  int tried;
  int32_t list[TRIED];
} Block;

static void look(Block *b, const uint8_t *p) {
#if defined(__AVX512BW__)
  for (int i = 0; i < 4; i++, p += 4 * b->w) b->own[i] = _mm512_inserti32x4(_mm512_inserti32x4(_mm512_inserti32x4(_mm512_castsi128_si512(_mm_loadu_si128((void *)p)),
      _mm_loadu_si128((void *)(p + b->w)), 1), _mm_loadu_si128((void *)(p + 2 * b->w)), 2), _mm_loadu_si128((void *)(p + 3 * b->w)), 3);
#elif defined(__AVX2__)
  for (int i = 0; i < 8; i++, p += 2 * b->w) b->own[i] = _mm256_inserti128_si256(_mm256_castsi128_si256(_mm_loadu_si128((void *)p)), _mm_loadu_si128((void *)(p + b->w)), 1);
#else
  b->own = p;
#endif
}

/* The sum of absolute differences; if it reaches `enough`, some number from there up */
static inline int sad(const Block *b, int vx, int vy, int enough) {
  const uint8_t *q = b->other + vy * b->w + vx;
  int s = 0;
  int64_t w = b->w;
#if defined(__AVX512BW__)
  for (int i = 0; i < 4 && s < enough; i++, q += 4 * w) {
    __m512i o = _mm512_inserti32x4(_mm512_inserti32x4(_mm512_inserti32x4(_mm512_castsi128_si512(_mm_loadu_si128((void *)q)), _mm_loadu_si128((void *)(q + w)), 1),
        _mm_loadu_si128((void *)(q + 2 * w)), 2), _mm_loadu_si128((void *)(q + 3 * w)), 3);
    s += (int)_mm512_reduce_add_epi64(_mm512_sad_epu8(b->own[i], o));
  }
#elif defined(__AVX2__)
  for (int i = 0; i < 8 && s < enough; i += 2, q += 4 * w) {
    __m256i o = _mm256_inserti128_si256(_mm256_castsi128_si256(_mm_loadu_si128((void *)q)), _mm_loadu_si128((void *)(q + w)), 1);
    __m256i p = _mm256_inserti128_si256(_mm256_castsi128_si256(_mm_loadu_si128((void *)(q + 2 * w))), _mm_loadu_si128((void *)(q + 3 * w)), 1);
    __m256i t = _mm256_add_epi64(_mm256_sad_epu8(b->own[i], o), _mm256_sad_epu8(b->own[i + 1], p));
    __m128i u = _mm_add_epi64(_mm256_castsi256_si128(t), _mm256_extracti128_si256(t, 1));
    s += _mm_cvtsi128_si32(u) + _mm_extract_epi16(u, 4);
  }
#else
  const uint8_t *p = b->own;
  for (int j = 0; j < BLOCK && s < enough; j++, p += w, q += w) for (int i = 0; i < BLOCK; i++) s += abs(p[i] - q[i]);
#endif
  return s;
}

static inline int inside(const Block *b, int vx, int vy) { return b->lowx <= vx && vx < b->highx && b->lowy <= vy && vy < b->highy; }
static inline int again(Block *b, int vx, int vy) {
  int32_t v = (vx & 0xffff) | (uint32_t)vy << 16;
  for (int i = 0; i < b->tried; i++) if (b->list[i] == v) return 1;
  if (b->tried < TRIED) b->list[b->tried++] = v;
  return 0;
}

/* Take the vector if it costs less */
static inline int check(Block *b, int vx, int vy, int more, int remember) {
  if (!inside(b, vx, vy) || (vx == b->x && vy == b->y && b->sad + (more * b->sad >> 8) >= b->cost)) return 0;
  if (remember && again(b, vx, vy)) return 0;
  int s = sad(b, vx, vy, more ? (int)(((int64_t)(b->cost + 1) * 256 + 255 + more) / (256 + more)) : b->cost), cost = s + (more * s >> 8);
  if (cost >= b->cost) return 0;
  b->x = vx; b->y = vy; b->sad = s; b->cost = cost;
  return 1;
}

/* Whether a vector whose difference is known is better: check() after the reckoning */
static inline void take(Block *b, int vx, int vy, int s) {
  int cost = s + (NEW * s >> 8);
  if (cost < b->cost) { b->x = vx; b->y = vy; b->sad = s; b->cost = cost; }
}

static void square(Block *b, int r, int cx, int cy, int remember) {
#if defined(__AVX512BW__)
  /* All eight next to a place at once: quicker than to look whether each can be left early */
  if (r == 1 && cx > b->lowx && cx < b->highx - 1 && cy > b->lowy && cy < b->highy - 1) {
    const uint8_t *q = b->other + (cy - 1) * b->w + cx - 1;
    int64_t w = b->w;
    int s[3][3];
    for (int x = 0; x < 3; x++) {
      __m512i sum[3] = {_mm512_setzero_si512(), _mm512_setzero_si512(), _mm512_setzero_si512()};
      const uint8_t *p = q + x;
      for (int i = 0; i < 4; i++, p += 4 * w) {
        __m128i row[6];
        for (int k = 0; k < 6; k++) row[k] = _mm_loadu_si128((void *)(p + k * w));
#define ROWS(k) _mm512_inserti64x4(_mm512_castsi256_si512(_mm256_inserti128_si256(_mm256_castsi128_si256(row[k]), row[k + 1], 1)), _mm256_inserti128_si256(_mm256_castsi128_si256(row[k + 2]), row[k + 3], 1), 1)
        for (int y = 0; y < 3; y++) if (x != 1 || y != 1) sum[y] = _mm512_add_epi64(sum[y], _mm512_sad_epu8(b->own[i], ROWS(y)));
      }
      for (int y = 0; y < 3; y++) s[y][x] = (int)_mm512_reduce_add_epi64(sum[y]);
    }
    take(b, cx, cy - 1, s[0][1]); take(b, cx, cy + 1, s[2][1]); take(b, cx - 1, cy, s[1][0]); take(b, cx + 1, cy, s[1][2]);
    take(b, cx - 1, cy - 1, s[0][0]); take(b, cx - 1, cy + 1, s[2][0]); take(b, cx + 1, cy - 1, s[0][2]); take(b, cx + 1, cy + 1, s[2][2]);
    return;
  }
#endif
  for (int i = 1 - r; i < r; i++) { check(b, cx + i, cy - r, NEW, remember); check(b, cx + i, cy + r, NEW, remember); }
  for (int j = 1 - r; j < r; j++) { check(b, cx - r, cy + j, NEW, remember); check(b, cx + r, cy + j, NEW, remember); }
  check(b, cx - r, cy - r, NEW, remember); check(b, cx - r, cy + r, NEW, remember); check(b, cx + r, cy - r, NEW, remember); check(b, cx + r, cy + r, NEW, remember);
}

static void hexagon(Block *b, int reach, int remember) {
  int cx = b->x, cy = b->y;
  if (reach > 1) {
    int side = -2;
    for (int d = 0; d < 6; d++) if (check(b, cx + HEX[d + 1][0], cy + HEX[d + 1][1], NEW, 0)) side = d;
    if (side != -2) {
      cx += HEX[side + 1][0]; cy += HEX[side + 1][1];
      for (int n = 1; n < reach / 2; n++) {
        if (!inside(b, cx, cy)) break;
        int turn = (side + 6) % 6;
        side = -2;
        for (int k = 0; k < 3; k++) if (check(b, cx + HEX[turn + k][0], cy + HEX[turn + k][1], NEW, 0)) side = turn - 1 + k;
        if (side == -2) break;
        cx += HEX[side + 1][0]; cy += HEX[side + 1][1];
      }
    }
    b->x = cx; b->y = cy;
  }
  square(b, 1, cx, cy, remember);
}

static void wide(Block *b) {
  for (int i = 1; i < BAD_RANGE; i += 2) { check(b, -i, 0, NEW, 0); check(b, i, 0, NEW, 0); }
  for (int i = 1; i < BAD_RANGE; i += 2) check(b, 0, i, NEW, 0);
  for (int i = 1; i < BAD_RANGE / 4 + 1; i++) for (int k = 0; k < 16; k++) check(b, HEX4[k][0] * i, HEX4[k][1] * i, NEW, 0);
  hexagon(b, BAD_RANGE, 0);
}

static inline int clamped(int64_t v, int low, int high) { return v > high ? high : v < low ? low : (int)v; }
static inline int median(int a, int b, int c) { int l = a < b ? a : b, h = a < b ? b : a, m = h < c ? h : c; return l > m ? l : m; }

/* a, b: two pictures w wide, h high; v: (rows, cols, 3); tiles: (count, 4) */
void search(const uint8_t *a, const uint8_t *b, int64_t w, int64_t h, int64_t *v, int64_t rows, int64_t cols, const int64_t *tiles, int64_t count, int top, int bottom, const int64_t *glob, int64_t bad) {
  int64_t many = 0;
  for (int64_t t = 0; t < count; t++, tiles += 4)
    for (int64_t by = tiles[0]; by < tiles[1]; by++)
      for (int64_t bx = tiles[2]; bx < tiles[3]; bx++) {
        int64_t x = bx * BLOCK, y = by * BLOCK, *mine = v + (by * cols + bx) * 3;
        Block k;
        k.w = w; k.other = b + y * w + x; k.tried = 0;
        k.lowx = -x; k.highx = w - x - BLOCK; k.lowy = -y; k.highy = h - y - BLOCK;
        look(&k, a + y * w + x);
        int g[4][3] = {{0}}, own[2];
#define CLIP(to, from) (to[0] = clamped((from)[0], k.lowx, k.highx), to[1] = clamped((from)[1], k.lowy, k.highy))
        CLIP(own, mine);
        if (bx) CLIP(g[1], mine - 3);
        if (by) CLIP(g[2], mine - 3 * cols);
        int64_t corner = by < rows - 1 && !top ? by + 1 : by - 1;
        if (corner >= 0 && bx < cols - 1) CLIP(g[3], v + (corner * cols + bx + 1) * 3);
        for (int i = 0; i < 2; i++) g[0][i] = by ? median(g[1][i], g[2][i], g[3][i]) : g[1][i];
        if (top) { own[0] = g[0][0]; own[1] = g[0][1]; }
        k.x = k.y = 0; k.sad = sad(&k, 0, 0, INT32_MAX); k.cost = k.sad + (ZERO * k.sad >> 8);
        int far[2];
        CLIP(far, glob);
        for (int n = 0; n < 2; n++) {
          int *p = n ? own : far, s = p[0] == k.x && p[1] == k.y ? k.sad : sad(&k, p[0], p[1], k.cost);
          if (s < k.cost) { k.x = p[0]; k.y = p[1]; k.sad = k.cost = s; }
          if (inside(&k, p[0], p[1])) again(&k, p[0], p[1]);
        }
        for (int n = 0; n < 4; n++) check(&k, g[n][0], g[n][1], 0, 1);
        if (bottom) hexagon(&k, 1, 1);
        else for (int r = 1, cx = k.x, cy = k.y; r <= LEVEL_PARAM; r++) square(&k, r, cx, cy, 1);
        if (by * cols + bx > 1 && k.sad > bad + bad * many / 16) { many++; wide(&k); }
        mine[0] = k.x; mine[1] = k.y; mine[2] = k.sad;
      }
}

/* blockdenoise._weights. flow: (r, c, 3); limits: (2, 256); out: (rows, cols, 4) */
void weights(const int64_t *restrict flow, int64_t r, int64_t c, const int64_t *restrict limits, const uint8_t *restrict bright, int64_t rows, int64_t cols, int64_t w, int64_t h, int16_t *restrict out) {
  float down = (float)r / (float)rows, right = (float)c / (float)cols;
  int32_t x0[4096], x1[4096];
  float tx[4096], low[3][4096], high[3][4096];
  if (cols > 4096 || c > 4096) abort();
  for (int64_t x = 0; x < cols; x++) { float f = (float)x * right; x0[x] = (int32_t)f; x1[x] = x0[x] + 1 < c - 1 ? x0[x] + 1 : c - 1; tx[x] = f - (float)x0[x]; }
  for (int64_t y = 0; y < rows; y++, bright += cols, out += 4 * cols) {
    float fy = (float)y * down;
    int64_t y0 = (int64_t)fy, y1 = y0 + 1 < r - 1 ? y0 + 1 : r - 1;
    float ty = fy - (float)y0;
    for (int k = 0; k < 3; k++) for (int64_t x = 0; x < c; x++) { low[k][x] = (float)flow[(y0 * c + x) * 3 + k]; high[k][x] = (float)flow[(y1 * c + x) * 3 + k]; }
    int32_t py = y * BLOCK, most_x = w - BLOCK, most_y = h - BLOCK;
    for (int64_t x = 0; x < cols; x++) {
      float a = (1.f - tx[x]) * (1.f - ty), b = tx[x] * (1.f - ty), d = (1.f - tx[x]) * ty, e = tx[x] * ty, v[3];
      int32_t i = x0[x], j = x1[x], px = x * BLOCK;
      for (int k = 0; k < 3; k++) v[k] = low[k][i] * a + low[k][j] * b + high[k][i] * d + high[k][j] * e;
      int32_t qx = px + (int32_t)(v[0] / right), qy = py + (int32_t)(v[1] / down), s = (int32_t)v[2];
      qx = qx < most_x ? qx : most_x; qy = qy < most_y ? qy : most_y;
      out[4 * x] = (qx > 0 ? qx : 0) - px; out[4 * x + 1] = (qy > 0 ? qy : 0) - py;
      double ss = (double)s * (double)s;
      for (int k = 0; k < 2; k++) {
        int64_t t = limits[256 * k + bright[x]];
        double tt = (double)(t * t);
        out[4 * x + 2 + k] = t > s ? (int16_t)(int32_t)((tt - ss) * 256. / (tt + ss)) : 0;
      }
    }
  }
}
