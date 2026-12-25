# Seam weights, fisheye masks and their refinement (template stitch)

Part of [what the SDK does](README.md); step numbers are those of the overview.

## 5. Seam weights

The seam plane comes from the offset string: both lens rotations are inverted, the mean optical axis check passes when the
axes are within 0.8 degrees of opposite, and the first lens's own image axes then define the frame (float32 matrices,
closed form 3x3 inverse in double). Lenses further out of line take another path, not implemented yet.

All float32, using glibc's `sinf/cosf/acosf/atan2f`; the division by pi is done in double. The weight falls linearly
from 1 to 0 across a band around the great circle between the lenses. The band's half width depends on z: on X6 it is
3 degrees down to z = -0.906, grows to 7.5 at z = -0.985 and stays there; X5 is the same as X6; on X4 and X4 Air it is 3 degrees
everywhere. The first and last rows copy their neighbours.

## 6. Fisheye masks

800x800, uint8 then float32. The lens circle is drawn with `cv::circle` at the radius of 98 degrees (half of 200, minus 2); radii
come from a degree 4 polynomial per lens type (`Lens::getCoeff`, `radial.py`), scaled so that half the field of view lands
on sqrt(fx fy) * rho * D(rho), rho = sin/(cos + xi). The lower edge is trimmed to an angle from a per-camera table. Border pixels are cleared,
then `cv::distanceTransform` (L2, 5x5) / 4.1 clipped to 1 gives a soft edge about 4 pixels wide.

X5 differs: its table angles and the circle are turned into squared pixel radii by looking the ray up in the lens map itself
(`calcSquareRadiusFromFOV`), not through the polynomial, and the circle stops at the table's last angle (97 degrees).

## 7. Refinement

Each lens's weight is multiplied by its mask, sampled bilinearly at the lens map position, where that leaves any weight
at all; then the left weight is normalised by the sum. Rows below 80 % of the height are straightened: one run of zeros in
the middle, ones at both ends and straight ramps between them.
