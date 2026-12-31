/* What a frame's lens maps and weights take, to the same bits: flowstate.lens_map and alpha.refine. Everything is added in the order it has there */
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#define STEPS 50
typedef struct { double xi, fx, fy, cx, cy, d[13]; } Lens;                      /* d as lens.Lens has it */
typedef struct { double q[4][64], x[64], y[64], z[64], u[64], v[64]; uint8_t ok[64]; } Few;         /* points that are reckoned at once */

static void mul(const double *d, const double *q, double *r) {
  double x = (q[2] * d[1] + q[0] * d[3]) - (q[1] * d[2] - q[3] * d[0]), y = (q[3] * d[1] + q[1] * d[3]) + (q[0] * d[2] - d[0] * q[2]);
  double z = (d[3] * q[2] - d[1] * q[0]) + (q[1] * d[0] + q[3] * d[2]), w = (d[3] * q[3] - d[1] * q[1]) - (q[0] * d[0] + q[2] * d[2]);
  r[0] = x; r[1] = y; r[2] = z; r[3] = w;
}

/* `at` of flowstate.lens_map with `project` of lens.py in it */
static void project(Few *restrict f, int n, const Lens *restrict lens, double least, double nu, double nv) {
  const double xi = lens->xi, *restrict d = lens->d, fx = lens->fx, fy = lens->fy, cx = lens->cx, cy = lens->cy;
  const double k1 = d[0], k2 = d[1], k3 = d[2], k4 = d[3], k5 = d[4], p1 = d[5], p2 = d[6], p3 = d[7], p4 = d[8], s1 = d[9], s2 = d[10], s3 = d[11], s4 = d[12];
  for (int i = 0; i < n; i++) {
    double qx = f->q[0][i], qy = f->q[1][i], qz = f->q[2][i], qw = f->q[3][i], a = f->x[i], b = f->y[i], c = f->z[i];
    double tx = c * qy - qz * b, ty = a * qz - c * qx, tz = b * qx - a * qy;
    tx = tx + tx; ty = ty + ty; tz = tz + tz;
    double x = (tz * qy - ty * qz) + (a + qw * tx), y = (tx * qz - tz * qx) + (b + qw * ty), z = ty * qx - tx * qy + (tz * qw + c);
    double r = sqrt(x * x + y * y + z * z), ok = z / r >= least, k = 1 / (r * xi + z);
    x = x * k; y = y * k;
    double r2 = x * x + y * y;
    double e = k1 * r2 + 1 + k2 * (r2 * r2) + r2 * (r2 * r2) * k3 + k4 * (r2 * (r2 * (r2 * r2))) + r2 * (r2 * (r2 * r2)) * r2 * k5;
    double g = p3 * r2 + p1, h = p4 * r2 + p2;
    double u = g * (x * x + x * x + r2) + x * e + (h + h) * (y * x) + s1 * r2 + s3 * (r2 * r2);
    double v = h * (y * y + y * y + r2) + y * e + (g + g) * (y * x) + r2 * s2 + r2 * r2 * s4;
    u = u * fx + cx; v = v * fy + cy;
    f->u[i] = (ok ? u : -1.) * nu; f->v[i] = (ok ? v : -1.) * nv; f->ok[i] = ok != 0;
  }
}

/* way: x, y and z of the points; lens: as the struct; rows: the 51 orientations; th, s, sign: between them, s 1 and th 0 where it goes straight; least: of the cosine that a lens sees */
void lens_map(int64_t w, int64_t h, const double *way, const Lens *lens, const double *mount, const double *view, const double *middle, const double (*rows)[4], const double *th, const double *s,
              const double *sign, const double *least, const double *src, float (*out)[3]) {
  double q[4], nu = 1. / (src[0] - 1), nv = 1. / (src[1] - 1);
  mul(mount, middle, q); mul(q, view, q);
  Few f;
  for (int64_t first = 0, all = w * h; first < all; first += 64) {
    int n = all - first < 64 ? all - first : 64, m = n, at[64], more[64], in[64];
    double u[64], v[64];
    for (int i = 0; i < n; i++) {
      for (int k = 0; k < 4; k++) f.q[k][i] = q[k];
      f.x[i] = way[first + i]; f.y[i] = way[all + first + i]; f.z[i] = way[2 * all + first + i];
    }
    project(&f, n, lens, *least, nu, nv);
    int inside = 0;
    for (int i = 0; i < n; i++) {
      u[i] = f.u[i]; v[i] = f.v[i];
      float *o = out[first + i];
      o[0] = o[1] = -1; o[2] = 0;
      if (f.ok[i]) in[inside++] = i;
    }
    memcpy(at, in, sizeof at); m = inside;
    for (int round = 0; round < 5; round++) {                       /* the last for all that are inside */
      if (round == 4 || !m) { round = 4; memcpy(at, in, sizeof at); m = inside; }
      if (!m) break;
      for (int j = 0; j < m; j++) {
        int i = at[j];
        double p = v[i] * 1. * STEPS, whole = floor(p), t = p - whole, r[4];
        if (whole < 0) memcpy(r, rows[0], sizeof r);
        else if (whole >= STEPS) memcpy(r, rows[STEPS], sizeof r);
        else {
          int k = whole;
          double a = th[k] ? sin((1. - t) * th[k]) / s[k] : 1. - t, b = (th[k] ? sin(t * th[k]) / s[k] : t) * sign[k];
          for (int c = 0; c < 4; c++) r[c] = rows[k][c] * a + rows[k + 1][c] * b;
        }
        mul(mount, r, r); mul(r, view, r);
        for (int c = 0; c < 4; c++) f.q[c][j] = r[c];
        f.x[j] = way[first + i]; f.y[j] = way[all + first + i]; f.z[j] = way[2 * all + first + i];
      }
      project(&f, m, lens, *least, nu, nv);
      if (round == 4) {
        for (int j = 0; j < m; j++) { float *o = out[first + at[j]]; o[0] = f.ok[j] ? f.u[j] : -1; o[1] = f.ok[j] ? f.v[j] : -1; o[2] = f.ok[j]; }
        break;
      }
      int left = 0;
      for (int j = 0; j < m; j++) {
        int i = at[j];
        double a = src[0] * (f.u[j] - u[i]), b = src[1] * (f.v[j] - v[i]);
        u[i] = f.u[j]; v[i] = f.v[j];
        if (sqrt(a * a + b * b) >= 4.) more[left++] = i;
      }
      memcpy(at, more, sizeof at); m = left;
    }
  }
}

/* alpha._bilinear */
static float between(const float *m, int64_t w, int64_t h, float u, float v) {
  float x = fmaxf(fminf(u * (float)w, (float)w - 1), 0), y = fmaxf(fminf(v * (float)h, (float)h - 1), 0);
  int64_t i = x, j = y, i1 = i + 1 < w ? i + 1 : w - 1, j1 = j + 1 < h ? j + 1 : h - 1;
  float ax = (1 - x) + (float)i, ay = (1 - y) + (float)j, bx = 1 - ax, a00 = ax * ay, a01 = ay - a00, a10 = ax - a00, a11 = (bx - ay) + a00;
  return ((m[j * w + i] * a00 + a01 * m[j * w + i1]) + a10 * m[j1 * w + i]) + a11 * m[j1 * w + i1];
}

static void straighten(float *r, int64_t n) {
  int64_t first = 0, last = n - 1, lo = n / 2, hi = n / 2;
  while (first < n && r[first] != 0) first++;
  while (last > 0 && r[last] != 0) last--;
  if (!last) last = n > 1;
  for (int64_t i = first; i < last; i++) r[i] = 0;
  while (lo > 0 && r[lo] != 1) lo--;
  if (!lo) lo = n;
  while (hi < n && r[hi] != 1) hi++;
  if (hi == n) hi = 0;
  if (hi > lo) { for (int64_t i = 0; i < lo; i++) r[i] = 1; for (int64_t i = hi; i < n; i++) r[i] = 1; }
  int64_t start = -1, end = -1;
  for (int64_t i = 0; i < n - 1; i++) {
    int flat = r[i] == 0 || r[i] == 1, flat1 = r[i + 1] == 0 || r[i + 1] == 1;
    if (flat && !flat1) start = i;
    else if (!flat && flat1) end = i + 1;
    if (r[0] != 1) {
      if (start == -1 && end != -1) start = 0;
      else if (start != -1 && end == -1 && i == n - 2) end = n - 1;
    }
    if (start != -1 && end != -1) {
      float k = (r[end] - r[start]) / (float)(end - start), from = r[start];
      if (k != 0 && end > start + 1) for (int64_t j = 1; j < end - start; j++) r[start + j] = fminf(fmaxf((float)j * k + from, 0), 1);
      start = end = -1;
    }
  }
}

/* alphas, maps (deep numbers a point), masks: the left lens's, then the right one's; use: whether that lens may be used at a point */
void refine(int64_t w, int64_t h, const float *alphas, const float *left, const float *right, int64_t deep, const float *mask0, const float *mask1, int64_t mw, int64_t mh, const uint8_t *use, float *out) {
  const float *maps[] = {left, right}, *masks[] = {mask0, mask1};
  for (int64_t i = 0, all = w * h; i < all; i++) {
    float a[2], p[2];
    for (int l = 0; l < 2; l++) {
      a[l] = use[l * all + i] ? alphas[l * all + i] : 0;
      p[l] = a[l] > 0 ? a[l] * between(masks[l], mw, mh, maps[l][i * deep], maps[l][i * deep + 1]) : 0;
    }
    if (p[0] > 0 || p[1] > 0) { a[0] = p[0]; a[1] = p[1]; }
    float s = a[0] + a[1];
    out[i] = s > 0 ? a[0] / s : a[0];
  }
  for (int64_t y = 0; y < h; y++) if (y > h * .8) straighten(out + y * w, w);
}

/* fusion._read. A plane of w by h, `line` samples from row to row */
static int32_t sample(const void *plane, int deep, int64_t w, int64_t h, int64_t line, float u, float v) {
  float x = fminf(u * (float)w, (float)w - 1), y = fminf(v * (float)h, (float)h - 1);
  int64_t i = x > 0 ? x : 0, j = y > 0 ? y : 0, i1 = i + 1 < w ? i + 1 : w - 1, j1 = j + 1 < h ? j + 1 : h - 1;
  float a = x > 0 ? x - (float)i : 0, b = y > 0 ? y - (float)j : 0;
#define P(j, i) (float)(deep ? ((const uint16_t *)plane)[(j) * line + (i)] : ((const uint8_t *)plane)[(j) * line + (i)])
  return ((P(j, i1) * a + P(j, i) * (1 - a)) * (1 - b)) + (P(j1, i1) * a + P(j1, i) * (1 - a)) * b;
#undef P
}

/* fusion._finer and Fusion._picture: the band of W by H points as a picture of blue, green and red. planes: three, with their w, h and line in `sizes`; colour: as there */
void band(const float (*m)[2], int64_t W, int64_t H, const void *y, const void *u, const void *v, const int64_t *sizes, int deep, const int64_t *colour, int64_t width, int64_t height, void *out) {
  float along = (W - 1.) / (width - 1.), down = (H - 1.) / (height - 1.);
  const void *planes[] = {y, u, v};
  for (int64_t r = 0; r < height; r++) for (int64_t c = 0; c < width; c++) {
    float x = (float)c * along, z = fminf((float)r * down, H - 1), at[2];
    int64_t i = x, j = z, i1 = (i + 1) % W, j1 = j + 1 < H ? j + 1 : H - 1;
    float a = (float)i + (1 - x), b = z > 0 ? (1 - z) + (float)j : 1, ab = a * b, k0 = b - ab, k2 = a - ab, k3 = ((1 - a) - b) + ab;
    for (int n = 0; n < 2; n++) at[n] = ((m[j * W + i1][n] * k0 + ab * m[j * W + i][n]) + m[j1 * W + i][n] * k2) + k3 * m[j1 * W + i1][n];
    if (!(at[0] > 0 && at[1] > 0)) continue;
    uint32_t p[3];                                                            /* it may overflow, as in the SDK */
    for (int n = 0; n < 3; n++) p[n] = (uint32_t)sample(planes[n], deep, sizes[3 * n], sizes[3 * n + 1], sizes[3 * n + 2], at[0], at[1]) << (deep ? 6 : 0);
    uint32_t l = (p[0] - (uint32_t)colour[1]) * (uint32_t)colour[0], U = p[1] - (128 << (deep ? 8 : 0)), V = p[2] - (128 << (deep ? 8 : 0));
    int32_t bgr[3] = {l + (uint32_t)colour[3] * U + 0x2000, l - (uint32_t)colour[4] * V - (uint32_t)colour[5] * U + 0x2000, l + (uint32_t)colour[2] * V + 0x2000};
    for (int n = 0; n < 3; n++) {
      int32_t q = bgr[n] >> 14, most = deep ? 65535 : 255;
      q = q < 0 ? 0 : q > most ? most : q;
      if (deep) ((uint16_t *)out)[(r * width + c) * 3 + n] = q; else ((uint8_t *)out)[(r * width + c) * 3 + n] = q;
    }
  }
}
