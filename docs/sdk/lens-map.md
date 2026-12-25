# Lens map

Part of [what the SDK does](README.md); step numbers are those of the overview.

## 4. Lens map

For column x and row y of a W x H grid (double precision):

    elevation = pi/2 - y * pi/(H-1)        azimuth = 2pi - x * 2pi/W
    ray = (cos el cos az, cos el sin az, sin el)
    q = Qy(pitch + 90 deg) * Qz(yaw) * Qx(roll)          (lens 0 of a pair: * Qz(180 deg))
    p = q ray;  (x, y) = p.xy / (|p| xi + p.z);  r2 = x^2 + y^2
    D = 1 + k1 r2 + k2 r2^2 + k3 r2^3 + k4 r2^4 + k5 r2^5;  a = p1 + p3 r2;  b = p2 + p4 r2
    u = x D + a (r2 + 2x^2) + 2 b x y + s1 r2 + s3 r2^2
    v = y D + b (r2 + 2y^2) + 2 a x y + s2 r2 + s4 r2^2
    pixel = (fx u + cx, fy v + cy)

f and c are first scaled by (decoded size - 1)/(calibration size - 1). The pixel is divided by (decoded size - 1) and
only then rounded to float32. A ray is outside the lens when p.z/|p| < cos(fov/2) - 0.01, with fov = 1.05 x the table
value for the lens type (210 deg for all four cameras); it gets v = -1/(n-1) and u = -1/(2n-1) in the merged texture.

The same loop does rolling shutter correction: it reads one of 51 quaternions per frame from the row the ray lands on and
repeats, at most 4 times, until the point moves less than 4 px. With FlowState off the result does not change.
