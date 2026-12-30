/* Two loops of the seam search in C: optflow._read and fdsflow._search, the same numbers to the last bit, see there. Nothing here may be fused or put in another order (native.py's flags) */
#include <math.h>
#include <stdint.h>
#include <string.h>

/* optflow._corners */
static void corners(const float *restrict v, int n, int size, int32_t *restrict i, int32_t *restrict i1, float *restrict a, float *restrict b, int32_t *restrict inside) {
  float last = (float)(size - 1);
  for (int k = 0; k < n; k++) {
    float x = last < v[k] ? last : v[k];
    inside[k] = x > 0;
    x = x > 0 ? x : 0;
    i[k] = (int32_t)x;
    i1[k] = i[k] + 1 < size - 1 ? i[k] + 1 : size - 1;
    a[k] = (1.f - x) + (float)i[k];
    b[k] = 1.f - a[k];
  }
}
enum { WIDE = 3 * 512 };
typedef struct { int32_t i[WIDE], i1[WIDE], inside[WIDE]; float a[WIDE], b[WIDE]; } Room;

/* luma: h rows of w, 8 bits or, `ten`, 16; line: (rows, cols, 2); out: (rows, cols), or `fine` three times that both ways. 0 if the strip is too wide */
int read_strip(const void *restrict luma, int64_t w, int64_t h, const float *restrict line, int64_t rows, int64_t cols, uint8_t *restrict out, int ten, int fine) {
  int n = 3 * cols;
  if (n > WIDE) return 0;
  const uint8_t *restrict p8 = luma;
  const uint16_t *restrict p16 = luma;
  Room across, along_x, along_y;
  float at[WIDE], u[WIDE], v[WIDE], near[4][WIDE], grid[2][4][WIDE];
  int32_t got[3][WIDE];
  float scale = 255.f / 1023.f, ninth = 1.f / 9.f, wide = (float)cols / (float)n, high = (float)rows / (float)(3 * rows), fw = (float)w, fh = (float)h;
  for (int x = 0; x < n; x++) at[x] = (float)x * wide;
  corners(at, n, cols, across.i, across.i1, across.a, across.b, across.inside);
  int32_t had = -1;
  for (int64_t r = 0; r < 3 * rows; r++) {
    float t = (float)r * high, y, z;
    int32_t j, j1, on;
    corners(&t, 1, rows, &j, &j1, &y, &z, &on);
    if (j != had) {                                   /* the same for about three rows. */
      const float *up = line + j * cols * 2, *low = line + j1 * cols * 2;
      for (int k = 0; k < 2; k++) for (int x = 0; x < n; x++) {
        int32_t i = 2 * across.i[x] + k, i1 = 2 * across.i1[x] + k;
        float p0 = up[i], p1 = up[i1], p2 = low[i], p3 = low[i1];
        grid[k][0][x] = p0; grid[k][1][x] = p1; grid[k][2][x] = p2; grid[k][3][x] = p3;
      }
      had = j;
    }
    for (int x = 0; x < n; x++) {
      float a = across.a[x], b = across.b[x], w00 = on ? a * y : a, w01 = on ? y - a * y : b, w10 = a - w00, w11 = (b - y) + w00;
      u[x] = ((grid[0][0][x] * w00 + grid[0][1][x] * w01) + w10 * grid[0][2][x]) + w11 * grid[0][3][x];
      v[x] = ((grid[1][0][x] * w00 + grid[1][1][x] * w01) + w10 * grid[1][2][x]) + w11 * grid[1][3][x];
    }
    for (int x = 0; x < n; x++) at[x] = u[x] * fw;
    corners(at, n, w, along_x.i, along_x.i1, along_x.a, along_x.b, along_x.inside);
    for (int x = 0; x < n; x++) at[x] = v[x] * fh;
    corners(at, n, h, along_y.i, along_y.i1, along_y.a, along_y.b, along_y.inside);
    for (int x = 0; x < n; x++) {
      int64_t k = along_x.i[x], k1 = along_x.i1[x], m = along_y.i[x] * w, m1 = along_y.i1[x] * w;
      if (ten) { near[0][x] = p16[m + k]; near[1][x] = p16[m + k1]; near[2][x] = p16[m1 + k]; near[3][x] = p16[m1 + k1]; }
      else { near[0][x] = p8[m + k]; near[1][x] = p8[m + k1]; near[2][x] = p8[m1 + k]; near[3][x] = p8[m1 + k1]; }
    }
    int32_t *row = got[r % 3];
    for (int x = 0; x < n; x++) {
      float p = along_x.a[x], fp = along_x.b[x], q = along_y.a[x], w00 = along_y.inside[x] ? p * q : p, w01 = along_y.inside[x] ? q - p * q : fp, w10 = p - w00, w11 = (fp - q) + w00;
      int32_t t = (int32_t)(((near[0][x] * w00 + near[1][x] * w01) + w10 * near[2][x]) + w11 * near[3][x]);
      if (ten) t = (int32_t)((float)t * scale + .5f);
      t = t < 255 ? t : 255;
      row[x] = ten || (u[x] > 0 && v[x] > 0) ? t : 0;
    }
    if (fine) for (int x = 0; x < n; x++) out[r * n + x] = (uint8_t)row[x];
    else if (r % 3 == 2) {
      int32_t sum[WIDE];
      for (int x = 0; x < n; x++) sum[x] = got[0][x] + got[1][x] + got[2][x];
      for (int c = 0; c < cols; c++) out[r / 3 * cols + c] = (uint8_t)rintf((float)(sum[3 * c] + sum[3 * c + 1] + sum[3 * c + 2]) * ninth);
    }
  }
  return 1;
}

enum { PATCH = 8, STRIDE = 3, STRIPES = 8, STEPS = 6, BORDER = 16 };
#define FAR 1e10f

typedef struct {
  const uint8_t *I0, *I1, *K0, *K1;         /* I0, K0: w wide; I1, K1: with a border, W wide */
  const float *weight;
  const int16_t *gx, *gy;
  int64_t w, W;
  float ymax, xmax;
} Pictures;

static inline float clamped(float v, float high) { float low = (float)(BORDER - PATCH) + 1.f; v = v > low ? v : low; return v < high ? v : high; }

/* fdsflow._cost of four displacements side by side; each adds its own numbers in the same order as alone */
typedef float four __attribute__((vector_size(16)));
typedef int32_t whole __attribute__((vector_size(16)));
static inline void costs(const Pictures *P, float inv, int64_t i, int64_t j, const float *sx, const float *sy, int many, float *out) {
  const uint8_t *q[4], *k[4];
  four w0, w1, w2, w3, s = {0}, sq = {0};
  whole n = {0};
  for (int c = 0; c < 4; c++) {
    int l = c < many ? c : 0;
    float y = clamped((sy[l] + (float)i) + (float)BORDER, P->ymax), x = clamped((sx[l] + (float)j) + (float)BORDER, P->xmax);
    int64_t yi = (int64_t)y, xi = (int64_t)x;
    float fy = y - (float)yi, fx = x - (float)xi, a = 1.f - fx, b = 1.f - fy;
    w0[c] = a * b; w1[c] = fx * b; w2[c] = a * fy; w3[c] = fy * fx;
    q[c] = P->I1 + yi * P->W + xi; k[c] = P->K1 + yi * P->W + xi;
  }
  const uint8_t *own = P->I0 + i * P->w + j, *mask = P->K0 + i * P->w + j;
  const float *weight = P->weight + i * P->w + j;
  for (int r = 0; r < PATCH; r++) {
    for (int c = 0; c < PATCH; c++) {
      if (!mask[c]) continue;
#define EACH(p, o) (four){p[0][o], p[1][o], p[2][o], p[3][o]}
      int64_t o = c, below = c + P->W;
      four d = (((EACH(q, o + 1) * w1 + EACH(q, o) * w0) + EACH(q, below) * w2) + EACH(q, below + 1) * w3) - (float)own[c];
      if (inv >= 0) d = d * (weight[c] * inv);
      whole seen = {-(k[0][o] != 0), -(k[1][o] != 0), -(k[2][o] != 0), -(k[3][o] != 0)};
      d = (four)((whole)d & seen);                   /* 0 more where one of the pictures has nothing */
      s += d; sq += d * d; n -= seen;
    }
    own += P->w; mask += P->w; weight += P->w;
    for (int c = 0; c < 4; c++) { q[c] += P->W; k[c] += P->W; }
  }
  for (int c = 0; c < many; c++) out[c] = n[c] > PATCH ? sq[c] - (s[c] * s[c]) / (float)n[c] : FAR;
}

/* fdsflow._step */
static inline void step(const Pictures *P, float inv, float mx, float my, int64_t i, int64_t j, float sx, float sy, float *cost, float *dx, float *dy) {
  float y = clamped(((float)i + sy) + (float)BORDER, P->ymax), x = clamped(((float)j + sx) + (float)BORDER, P->xmax);
  int64_t yi = (int64_t)y, xi = (int64_t)x;
  float fy = y - (float)yi, fx = x - (float)xi, a1 = 1.f - fx, b1 = 1.f - fy, w0 = a1 * b1, w1 = fx * b1, w2 = a1 * fy, w3 = fy * fx;
  const uint8_t *q = P->I1 + yi * P->W + xi, *k = P->K1 + yi * P->W + xi;
  four t = {0};                                      /* the sums of d, d * d, gx * d, gy * d */
  int n = 0;
  for (int r = 0; r < PATCH; r++, q += P->W, k += P->W) {
    const int64_t at = (i + r) * P->w + j;
    float d[PATCH];
    for (int c = 0; c < PATCH; c++) d[c] = ((((float)q[c + 1] * w1 + (float)q[c] * w0) + (float)q[c + P->W] * w2) + (float)q[c + P->W + 1] * w3) - (float)P->I0[at + c];
    if (inv >= 0) for (int c = 0; c < PATCH; c++) d[c] = d[c] * (P->weight[at + c] * inv);
    for (int c = 0; c < PATCH; c++) {
      if (!(P->K0[at + c] && k[c])) continue;
      t += (four){1.f, d[c], (float)P->gx[at + c], (float)P->gy[at + c]} * d[c];
      n++;
    }
  }
  if (!n) { *cost = *dx = *dy = 0; return; }
  float m = (float)n;
  *cost = t[1] - (t[0] * t[0]) / m; *dx = t[2] - (mx * t[0]) / m; *dy = t[3] - (my * t[0]) / m;
}

/* T: (6, hs, ws); U, V, HU, HV: (h, w); heavy, full: hs; low, high: two numbers each; Sx, Sy: (hs, ws) */
void search_patches(const uint8_t *I0, const uint8_t *I1, const uint8_t *K0, const uint8_t *K1, const float *weight, const int16_t *gx, const int16_t *gy, const float *T, const float *U, const float *V,
                    const float *HU, const float *HV, const uint8_t *heavy, const uint8_t *full, const float *low, const float *high, float *Sx, float *Sy, int64_t h, int64_t w, int64_t hs, int64_t ws) {
  Pictures P = {I0, I1, K0, K1, weight, gx, gy, w, w + 2 * BORDER, (float)(BORDER + h - 1), (float)(BORDER + w - 1)};
  int64_t size = (hs + STRIPES - 1) / STRIPES, half = PATCH / 2, all = hs * ws;
  float x0 = low[0] < high[0] ? low[0] : high[0], x1 = low[0] < high[0] ? high[0] : low[0], y0 = low[1] < high[1] ? low[1] : high[1], y1 = low[1] < high[1] ? high[1] : low[1];
  for (int64_t stripe = 0; stripe < STRIPES; stripe++) {
    int64_t a = stripe * size < hs ? stripe * size : hs, b = (stripe + 1) * size < hs ? (stripe + 1) * size : hs;
    for (int sweep = 0; sweep < 2; sweep++) {
      int64_t way = sweep ? -1 : 1, first = sweep ? b - 1 : a, left = sweep ? ws - 1 : 0;
      for (int64_t m = 0; m < b - a; m++) {
        int64_t p = first + way * m;
        for (int64_t k = 0; k < ws; k++) {
          int64_t q = left + way * k, i = p * STRIDE, j = q * STRIDE, at = p * ws + q, mid = (i + half) * w + j + half;
          float inv = -1, x[4], y[4], c[4];
          if (!sweep) { Sx[at] = U[mid]; Sy[at] = V[mid]; }
          if (heavy[p]) { float t = T[5 * all + at]; inv = t > 0 ? 1.f / t : 0; }
          int many = 2;
          x[0] = Sx[at]; y[0] = Sy[at]; x[1] = HU[mid]; y[1] = HV[mid];
          if (k) { x[many] = Sx[at - way]; y[many++] = Sy[at - way]; }
          if (m) { x[many] = Sx[at - way * ws]; y[many++] = Sy[at - way * ws]; }
          costs(&P, inv, i, j, x, y, many, c);
          float best = c[0];
          for (int n = 1; n < many; n++) if (best > c[n]) { best = c[n]; Sx[at] = x[n]; Sy[at] = y[n]; }
          if (!full[p]) continue;
          float xx = T[at], yy = T[all + at], xy = T[2 * all + at], det = xx * yy - xy * xy;
          if (!(fabsf(det) >= .001f)) det = .001f;
          float i11 = yy / det, i12 = -xy / det, i22 = xx / det, u = Sx[at], v = Sy[at], before = FAR;
          for (int n = 0; n < STEPS; n++) {
            float cost, dx, dy;
            step(&P, inv, T[3 * all + at], T[4 * all + at], i, j, u, v, &cost, &dx, &dy);
            u = u - (i11 * dx + i12 * dy); v = v - (dx * i12 + dy * i22);
            if (cost >= before) break;
            before = cost;
          }
          float ex = u - Sx[at], ey = v - Sy[at];
          if (!(sqrtf(ex * ex + ey * ey) <= (float)PATCH)) continue;
          if (x0 < u && u < x1 && y0 < v && v < y1) { Sx[at] = u; Sy[at] = v; }
        }
      }
    }
  }
}
