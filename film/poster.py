"""poster.py PICTURE OUT.jpg: the picture 1600 wide with a play mark in the middle"""
import sys

import cv2
import numpy as np

a = cv2.imread(sys.argv[1])
w, h, k = 1600, round(1600 * a.shape[0] / a.shape[1]), 4
a = cv2.resize(a, (w, h), interpolation=cv2.INTER_AREA).astype(float)
disc, mark = np.zeros((h * k, w * k), np.uint8), np.zeros((h * k, w * k), np.uint8)
x, y, r = w * k // 2, h * k // 2, 92 * k
cv2.circle(disc, (x, y), r, 255, -1)
cv2.fillPoly(mark, [np.array([[x - .32 * r, y - .5 * r], [x - .32 * r, y + .5 * r], [x + .56 * r, y]], int)], 255)
disc, mark = (cv2.resize(m, (w, h), interpolation=cv2.INTER_AREA)[..., None] / 255. for m in (disc, mark))
a = a * (1 - .6 * disc)
a = a * (1 - mark) + 255 * mark
for quality in range(90, 40, -3):
    data = cv2.imencode(".jpg", np.uint8(a.clip(0, 255) + .5), [cv2.IMWRITE_JPEG_QUALITY, quality])[1]
    if len(data) < 220000:
        break
open(sys.argv[2], "wb").write(data.tobytes())
