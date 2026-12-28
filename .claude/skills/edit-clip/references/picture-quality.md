# Picture quality: what goes wrong and what to do

Find out which problem it is before you change anything. Look at a still at full size, in the darkest and fastest part of the picture; a bright still area always looks fine.

| Complaint | Usual cause | First thing to do |
|---|---|---|
| soft, "low resolution" | the view is narrow, so the lens picture is enlarged too far | a larger `fov`, or a smaller output |
| coarse grain or hatching in leaves, water, rock | the camera's own compression, enlarged | the same; a stronger clean-up only smears |
| an edge is squeezed and released | the camera's path, seen through a wide view | slow it down, one direction only |
| things near the camera double, bend or tear | the two lenses see them from different places | another `stitch`, see [what to use when](../../../../docs/what-to-use-when.md) |
| flat, dull colours | that is how the camera records | offer `"enhance": "natural"` or `"vivid"` |
| dark ground under a bright sky | | offer `"look": "hdr"`, `"look-strength"` 0 to 100 |
| a milky patch that stays put while the camera moves | fog or a smear on a lens | `"defog": 100`; clips of 24 seconds or more |
| bands or flicker under lamps | mains light | `"deflicker": "auto"`, `"50"` or `"60"`; tested on simulated light only |
| violet rims at bright edges | the lens | `"defringe"` above 50, its default |
| wrong picture outside, tilted horizon | `flowstate` off, or the wrong `accessory` | take those options out. If `accessory` was not given, compare what `instant info` says was on the lenses with what the person knows, and name the right one |

These names stand in `"options"`, of the project or of one shot. A veil of real mist moves with the scene; fog on a lens does not. That tells them apart.

## Width and sharpness

An X4 lens records about 15.5 pixels per degree, and nothing brings back what it did not record. The numbers say how much the middle of a 16:9 picture is enlarged; above about 1.7 it looks soft.
Computed from the projection, not measured; other cameras differ somewhat.

| View | Shows, high x across | at 1920x1080 | at 3840x2160 |
|---|---|---|---|
| `perspective`, fov 40 | 40 x 66 | 1.7 | 3.3 |
| `perspective`, fov 50 | 50 x 79 | 1.3 | 2.6 |
| `perspective`, fov 60 | 60 x 91 | 1.05 | 2.1 |
| `perspective`, fov 75 | 75 x 108 | 0.8 | 1.6 |
| `perspective`, fov 90 | 90 x 121 | 0.6 | 1.2 |
| `fisheye`, fov 45 | 72 x 114 | 0.9 | 1.8 |
| `fisheye`, fov 60 | 95 x 142 | 0.7 | 1.3 |
| `fisheye`, fov 75, its default | 118 x 165 | 0.5 | 1.0 |

In a `perspective` picture the edges are enlarged much more than the middle and people there look stretched. For more than about 100 degrees across take `fisheye`, the action-camera look, or
`panini`, which keeps upright lines straight.

## Keeping a wide shot calm

Shake is taken out already. What still looks restless is the virtual camera: in a wide view a pan changes the size of things at the edge, and a tilt bends the horizon. Keep yaw to 3 or 4 degrees a second and
pitch to about 1.5, without turning back. A shot that has to swing faster is better cut in two.

A wide view also sees more of whoever carries the camera. Look at stills along the whole path; where the free window is narrower than the picture, make the view a little narrower for that stretch only.
