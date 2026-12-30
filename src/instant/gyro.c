/* The loops of gyro.py over every sample, to the same doubles: everything is added in the order it has there */
#include <math.h>
#include <stdint.h>
#include <stdlib.h>

#define LENGTH 501
#define HALF 50
#define VAR 5e-6
#define MEAN .03

typedef struct { double (*a)[3], (*b)[3], mean[3]; int64_t na, nb, ia, ib; } Still;

static void add(Still *s, const double *g) {
  double (*a)[3] = s->a, (*b)[3] = s->b, var[3], mean[3];
  int64_t at = s->na++;
  for (int i = 0; i < 3; i++) a[at][i] = at ? a[at - 1][i] + g[i] : g[i];
  int64_t n = s->na - s->ia;
  if (n > 2 * HALF) {
    const double *m = a[at - HALF], *f = a[at - 2 * HALF], *x = a[at], d = HALF + 1;
    for (int i = 0; i < 3; i++) {
      double u = ((f[i] + x[i]) - (m[i] + m[i])) / d, v = u * u;
      b[s->nb][i] = s->nb ? v + b[s->nb - 1][i] : v;
    }
    s->nb++;
  }
  int64_t k = s->nb - s->ib;
  int known = 0;
  if (k > LENGTH - 2 * HALF) {
    for (int i = 0; i < 3; i++) var[i] = (b[s->nb - 1][i] - b[s->ib][i]) / (double)(k - 1);
    s->ib++; known++;
  }
  if (n > LENGTH) {
    for (int i = 0; i < 3; i++) mean[i] = (a[at][i] - a[s->ia][i]) / (double)(n - 1);
    s->ia++; known++;
  }
  if (known < 2) return;
  for (int i = 0; i < 3; i++) if (!(fabs(mean[i]) < MEAN && fabs(var[i]) < VAR)) return;
  for (int i = 0; i < 3; i++) s->mean[i] = mean[i];
}

static void unit(double *q) {
  double x = q[0], y = q[1], z = q[2], w = q[3], n = (z * z + x * x) + (w * w + y * y);
  if (n > 0) { n = sqrt(n); q[0] = x / n; q[1] = y / n; q[2] = z / n; q[3] = w / n; }
}

/* f: n rows of acceleration, angular velocity and time; before: m rows that only tell whether the camera lay still. 0 if there is no memory */
int integrate(const double (*f)[7], int64_t n, const double (*before)[7], int64_t m, double *ts, double (*qs)[4], double (*acc)[3]) {
  Still s = {malloc((n + m) * 24), malloc((n + m) * 24)};
  int good = s.a && s.b;
  if (good) {
    for (int64_t i = 0; i < m; i++) add(&s, before[i] + 3);
    double px = f[0][3], py = f[0][4], pz = f[0][5], pt = f[0][6], q[4] = {0, 0, 0, 1}, sx = f[0][0], sy = f[0][1], sz = f[0][2];
    for (int64_t i = 0; i < n; i++) {
      double a0 = f[i][0], a1 = f[i][1], a2 = f[i][2], t = f[i][6];
      if (i) {
        add(&s, f[i] + 3);
        double gx = f[i][3] - s.mean[0], gy = f[i][4] - s.mean[1], gz = f[i][5] - s.mean[2], dt = t - pt;
        double x = -(gx + px) * .5 * dt, y = -(gy + py) * .5 * dt, z = -(gz + pz) * .5 * dt, k = sqrt(x * x + y * y + z * z), d[4];
        if (k > 1e-5) { double o = sin(.5 * k); d[0] = x * o / k; d[1] = y * o / k; d[2] = o * z / k; d[3] = cos(.5 * k); }
        else { d[0] = x * .5; d[1] = y * .5; d[2] = z * .5; d[3] = 1.; }
        unit(d);
        double qx = q[0], qy = q[1], qz = q[2], qw = q[3], dx = d[0], dy = d[1], dz = d[2], dw = d[3];
        q[0] = (qz * dy + qx * dw) - (qy * dz - qw * dx); q[1] = (qw * dy + qy * dw) + (qx * dz - qz * dx);
        q[2] = (dw * qz - dy * qx) + (qy * dx + qw * dz); q[3] = (dw * qw - dy * qy) - (qx * dx + qz * dz);
        unit(q);
        ts[i] = (pt + t) * .5 + .001;
        px = gx; py = gy; pz = gz; pt = t;
        double ux = -q[0], uy = -q[1], uz = -q[2], w = q[3], tx = uy * a2 - a1 * uz, ty = uz * a0 - a2 * ux, tz = a1 * ux - a0 * uy;
        tx = tx + tx; ty = ty + ty; tz = tz + tz;
        sx = ((tx * w + a0) + (tz * uy - ty * uz)) + sx;
        sy = ((ty * w + a1) + (uz * tx - tz * ux)) + sy;
        sz = ((w * tz + a2) + (ty * ux - tx * uy)) + sz;
      } else ts[0] = pt;
      for (int j = 0; j < 4; j++) qs[i][j] = q[j];
      acc[i][0] = sx; acc[i][1] = sy; acc[i][2] = sz;
    }
  }
  free(s.a); free(s.b);
  return good;
}

/* c: b0, b1, b2, a1, a2 and the state z0, z1 */
void filter(const double *c, const double *x, int64_t n, double *y) {
  double z0 = c[5], z1 = c[6];
  y[0] = c[0] * x[0] + z0;
  for (int64_t i = 1; i < n; i++) {
    if (i > 1) z1 = c[2] * x[i - 2] - c[4] * y[i - 2];
    z0 = c[1] * x[i - 1] - c[3] * y[i - 1] + z1;
    y[i] = c[0] * x[i] + z0;
  }
}

/* The last loop of `orientation` */
void upright(const double (*qs)[4], const double (*gravity)[3], int64_t n, double (*out)[4]) {
  double r[4] = {0, 0, 0, 1};
  for (int64_t i = 0; i < n; i++) {
    double gx = gravity[i][0], gy = gravity[i][1], gz = gravity[i][2], qx = qs[i][0], qy = qs[i][1], qz = qs[i][2], qw = qs[i][3], rx = r[0], ry = r[1], rz = r[2], rw = r[3];
    double tx = -gz * ry - -gy * rz, ty = -gx * rz - -gz * rx, tz = -gy * rx - -gx * ry;
    tx = tx + tx; ty = ty + ty; tz = tz + tz;
    double x = (tz * ry - ty * rz) + (rw * tx - gx), y = (tx * rz - tz * rx) + (rw * ty - gy), z = (ty * rx - tx * ry) + (tz * rw - gz), k = z * z + (x * x + y * y);
    if (k > 0) { k = sqrt(k); x = x / k; y = y / k; z = z / k; }
    double w = sqrt((z + 1.) * .5), dx = 1., dy = 0., dw = 0.;
    if (!(w <= 1e-6)) { dx = .5 * y / w; dy = -.5 * x / w; dw = w; }
    r[0] = (dy * rz + dw * rx) - (ry * 0. - dx * rw); r[1] = (dy * rw + dw * ry) + (rx * 0. - dx * rz);
    r[2] = (dw * rz - dy * rx) + (dx * ry + rw * 0.); r[3] = (dw * rw - dy * ry) - (dx * rx + rz * 0.);
    unit(r);
    double cx = -r[0], cy = -r[1], cz = -r[2], cw = r[3];
    out[i][0] = (cz * qy + cx * qw) - (cy * qz - cw * qx); out[i][1] = (cw * qy + cy * qw) + (cx * qz - cz * qx);
    out[i][2] = (qw * cz - qy * cx) + (cy * qx + cw * qz); out[i][3] = (qw * cw - qy * cy) - (cx * qx + cz * qz);
  }
}
