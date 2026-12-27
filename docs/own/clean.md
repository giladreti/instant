# Clean-up for narrow views: tried and left out

There is no `--clean`. This is why.

## The problem

A narrow view enlarges a small part of the sphere, and with it the camera's compression: grain and blocks, mostly in leaves and rock.

## What was tried

`look360`'s clean-up: every pixel becomes the mean of similar patches near it and in the frames before and after, moved along with the picture. It was run after the denoise that
`instant` has on by default. To know what is true, sharp camera photos were moved like a camera would, encoded with x265 at several bitrates, denoised, cleaned and compared with the photo.
The clean-up was told the exact motion, which it would have to guess in a real clip.

## What was measured

Leaves. dB: closeness to the truth. Detail: the share of true texture that is left. False: texture that is not in the photo.

| | 0.15 bits a pixel | 0.04 bits a pixel | 0.02 bits a pixel, fast |
|---|---|---|---|
| As encoded | 38.92 dB, 0.97, 2.67 | 30.56 dB, 0.84, 6.31 | 25.66 dB, 0.52, 8.18 |
| Default denoise | 38.78, 0.96, 2.67 | 30.62, 0.83, 6.19 | 25.70, 0.52, 8.00 |
| + clean-up, weak (0.5) | 38.40, 0.94, 2.67 | 30.67, 0.82, 6.03 | 25.71, 0.51, 7.86 |
| + clean-up, medium (0.8) | 37.87, 0.93, 2.79 | 30.67, 0.81, 5.95 | 25.72, 0.50, 7.73 |
| + clean-up, strong (1.3) | 36.65, 0.90, 3.14 | 30.53, 0.79, 5.87 | 25.69, 0.49, 7.52 |

Rock and ferns behave the same. At good bitrates it only moves the picture away from the truth. At very low ones it gains 0.05 dB at best, which nobody sees, and pays with detail.
In real X4 views medium strength takes 10 to 27% of the fine texture and strong 17 to 36%; to the eye the leaves look smeared. The reason is that the encoder's grain is as strong as the real texture
and moves with it, so no filter of this kind can tell them apart. `look360` ran at about a fifth of its speed with it, and its results had been called blurry.

The encoder of the test is not the camera's, so the numbers are a guide.

## What to do instead

Use a wider field of view, or a smaller output: 1280x720 instead of 1920x1080 for a very narrow view. The default denoise stays on.
