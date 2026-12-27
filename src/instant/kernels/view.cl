/* A flat view: the direction a pixel looks at, for the camera of view.py. The SDK draws a sphere of triangles through
 * HybridProject of its vertex shader; this is the same projection turned round, per pixel.
 * v: the camera's axes (right, up, back), half width and height of the picture at distance 1, distance, Panini or not.
 * Returns false beside the sphere. */
bool view_ray(int2 p, const float *v, float3 *ray) {
  float x = ((2.0f * p.x + 1.0f) / get_global_size(0) - 1.0f) * v[9], y = ((2.0f * p.y + 1.0f) / get_global_size(1) - 1.0f) * v[10], d = v[11];
  float3 c;
  if (v[12] > 0.0f) {                                   /* PaniniProject: x = s sin(lon), y = s tan(lat), s = (d + 1) / (d + cos(lon)) */
    float k = x * x / ((d + 1.0f) * (d + 1.0f)), r = 1.0f + k * (1.0f - d * d);
    if (r < 0.0f) return false;
    float co = (sqrt(r) - k * d) / (k + 1.0f), t = (d + co) / (d + 1.0f);
    if (t <= 0.0f) return false;
    c = normalize((float3)(x * t, y * t, -co));
  } else {                                              /* from d behind the centre to the far side of the sphere; the near one is culled */
    float a = x * x + y * y + 1.0f, r = d * d - a * (d * d - 1.0f);
    if (r < 0.0f) return false;
    float t = (d + sqrt(r)) / a;
    c = (float3)(x * t, y * t, d - t);
  }
  *ray = c.x * vload3(0, v) + c.y * vload3(1, v) + c.z * vload3(2, v);
  return true;
}
