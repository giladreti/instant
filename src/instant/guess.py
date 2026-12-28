"""Was there a lens guard, dive case or filter in front of the lenses? As the SDK finds out by itself (-camera_accessory_type -1,
`RenderModelCreator::DetectedAccessoryType`): the clip's notes, a sensor in the camera, and pictures of the clip. See docs/sdk/accessories.md."""
import struct
import subprocess
from collections import Counter
from dataclasses import dataclass

import cv2
import numpy as np

from . import accessory, coolingshell, dynamic, lens, mask, meta
from .alpha import F, _bilinear, _turn, acosf, cosf, sinf

COLS, STEP = 1200, F(.0036)                    # columns of a belt all round; the lens curve is a table with this step in degrees
WET = F(.85)                                   # red and green against blue: less than this is under water


def _curve(kind):
    """Radius by angle, a table: `initProtectorClassify`"""
    a = np.cumsum(np.r_[0, np.full(int((lens.fov(kind) / 2 + 20) / float(STEP)) + 2, float(STEP))])
    a = a[a <= lens.fov(kind) / 2 + 20]
    c = mask.COEFF[kind]
    return (((c[1] * a + c[0]) + a * a * c[2] + c[3] * (a * (a * a))) + a * (a * a) * a * c[4]).astype(F)


def belt(grey, l, first, seen=84.5, margin=False):
    """The rim of a lens image unrolled: the rows go from `seen` degrees above the plane between the lenses down to it (`DirectMatcher::getImage`,
    `Dewarper::getLongitudeImage`)"""
    rows = int(F(F(F(90) - F(seen)) * F(COLS)) / F(180))
    top = F(F(int(F(F(seen) * F(COLS)) / F(360))) * F(360)) / F(COLS)
    above = int(F(F(COLS // 2) * top) / F(180))
    yaw, pitch, roll = l.euler
    r = _turn(_turn(_turn(np.eye(3, dtype=F), "pitch", F(pitch) + F(90)), "yaw", yaw), "roll", roll)
    r = _turn(_turn(r, "yaw", 180) if first else r, "pitch", 90)
    a = (np.arange(above, above + rows).astype(F).astype(float) * np.pi / (COLS // 2 - 1)).astype(F)[:, None]
    p = (F(6.2831855) - np.arange(COLS).astype(F) * F(6.2831855) / F(COLS))[None]
    x, y, z = cosf(p) * sinf(a), sinf(a) * sinf(p), cosf(a)
    x, y, z = ((r[i, 0] * x + r[i, 1] * y) + r[i, 2] * z for i in range(3))
    n = np.sqrt((x * x + y * y) + z * z)
    x, y, deg = x / n, y / n, acosf(z / n) / F(.017453292)
    table, half, edge = _curve(l.type), F(lens.fov(l.type) / 2), mask.edge_radius(l, lens.fov(l.type))
    c = [float(v) for v in mask.COEFF[l.type]]
    h2, h3 = F(half * half), F(half * F(half * half))
    whole = F(F(F(F(F(c[1] * half) + c[0]) + F(c[2] * h2)) + F(c[3] * h3)) + F(F(h3 * half) * c[4]))
    d = F(edge / whole) * table[np.minimum((deg / STEP + F(.5)).astype(int), len(table) - 1)]
    out = np.sqrt(x * x + y * y)
    w, h = l.size
    cx = F(l.c[0]) if first else F(F(l.c[0] + w) - F(w))
    u, v = (x * d / out + cx) / F(w), (y * d / out + F(l.c[1])) / F(h)
    inside = (deg < half + F(10)) & (margin | (d <= edge)) & (u > 0) & (u < 1) & (v > 0) & (v < 1)
    return np.where(inside, _bilinear(grey, u, v), 0).astype(np.uint8)


HOG = cv2.HOGDescriptor((400, 32), (16, 16), (8, 8), (8, 8), 9, 1, -1., 0, .2, True)
FACE_HOG = cv2.HOGDescriptor((96, 32), (16, 16), (8, 8), (8, 8), 9, 1, -1., 0, .2, True)


def _rim(picture, l, first):
    w = picture.shape[1] // 2
    grey = cv2.cvtColor(picture[:, :w] if first else picture[:, w:], cv2.COLOR_BGR2GRAY)
    return belt(grey, l, first, *(80.7, True) if l.type in (86, 107) else ())   # a wider belt for X4 in water and behind guard A


def belts(picture, offset):
    """The rims of both lenses through the lens of `offset`, and its lens type (`getOriginBeltForCompareOffset`)"""
    left, right = lens.parse(offset)
    return _rim(picture, left, True), _rim(picture, right, False), left.type


def alike(left, right, kind):
    """How well the two belts agree: structural similarity and how much of them is not dark (`compareOffsetUsingSSIM`)"""
    y = 19 if kind in (86, 107) else 7
    a, b = (m[y:len(m) - (21 if y == 19 else 7), 100:1100] for m in (left, right))
    lit = F(sum(np.count_nonzero(m > 20) for m in (a, b))) / F(2 * a.size)
    disc = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    none = [cv2.dilate((m == 0).astype(np.uint8) * 255, disc) for m in (a, b)]
    return F(.699999988079071 * _ssim(a, b, 255 - (none[0] | none[1])) + float(lit * F(.3)))


def _ssim(a, b, mask):
    """`getMSSIM`, OpenCV's example of it"""
    blur = lambda m: cv2.GaussianBlur(m, (11, 11), 1.5)
    a, b = a.astype(F), b.astype(F)
    ma, mb = blur(a), blur(b)
    aa, bb, ab = ma * ma, mb * mb, ma * mb
    va, vb, vab = blur(a * a) - aa, blur(b * b) - bb, blur(a * b) - ab
    top = (ab * F(2) + F(6.5025)) * (vab * F(2) + F(58.5225))
    return cv2.mean(top / ((aa + bb + F(6.5025)) * (va + vb + F(58.5225))), mask)[0]


def moves(left, right, far):
    """How far each of 60 pieces of the seam is off between the two belts, and how much there is to see in it (`calcDisparityDynamicStitch`)"""
    a, b = (np.ascontiguousarray(np.rot90(m[:, 100:1100])) for m in (left, right))
    d = dynamic.Dynamic([(m == 0).astype(np.uint8) * 255 for m in (a, b)], True, [], np.inf, .97, across=3, deg=F(.37), right=far or None, apart=4.)
    d(a, b)
    rich = np.zeros(len(d.final), F)
    for r, f in enumerate(d.final):
        if f:
            p, q = f[2][0] // d.w, (f[2][0] + f[2][2]) // d.w
            rich[r] = F(sum(d.last["texture"][r][p:q])) / F(F(d.h * d.w) * F(q - p)) if q > p else 0
    return d.mean, rich


def nearer(one, two, far, strict=False, either=False):
    """Which pair of belts has its two sides closer together (`compareUsingDisparity`): 0, 1 or -1 for neither, and whether that is sure"""
    (ma, ra), (mb, rb) = moves(*one, far), moves(*two, far)
    n, seen = len(ra), (np.count_nonzero(ra > 0), np.count_nonzero(rb > 0))
    total, count, crossed = F(0), 0, 0
    for a, b, p, q in zip(ma[:, 0], mb[:, 0], ra, rb):
        if p == 0 or q == 0:
            continue
        apart = abs(a) - abs(b)
        if a < 0 and b > 0 and apart < 0:
            apart, crossed = apart + apart, crossed + (b > 5)
        total, count = total + apart * ((p + q) * F(.5)), count + 1
    total = total / F(count) if count else total
    if crossed > 3 and strict:
        return 0, seen[0] >= n >> 2
    if 0 in seen:
        first = seen[1] == 0
        return (0 if first else 1, True) if either and seen[1 - first] > n >> 2 else (-1, False)
    return (0, seen[0] >= n >> 2) if total <= 0 else (1, seen[1] >= n >> 2)


def blueness(picture, offset):
    """Red against blue over green against blue inside the lens circles, on a small picture (`DetectUnderWater`, `CalcColorRate`)"""
    w, red, green, n = picture.shape[1] // 2, F(0), F(0), 0
    for i, l in enumerate(lens.parse(offset)):
        small = cv2.resize(picture[:, i * w:(i + 1) * w], (50, 50), interpolation=cv2.INTER_LINEAR)
        lw, lh = l.size
        disc = np.zeros((int(F(lh) * F(.2)), int(F(lw) * F(.2))), np.uint8)
        cv2.circle(disc, (int(F(l.c[0]) * F(.2)), int(F(l.c[1]) * F(.2))), int(float(F(.2) * F(mask.edge_radius(l, lens.fov(l.type)))) * .7), 255, -1)
        b, g, r = small[(cv2.resize(disc, (50, 50), interpolation=cv2.INTER_LINEAR) != 0) & (small[..., 0] != 0)].astype(F).T
        red, green, n = np.cumsum(np.r_[red, r / b])[-1], np.cumsum(np.r_[green, g / b])[-1], n + len(b)
    return (red / F(n)) / (green / F(n)) if n else F(1)


def _score(hog, grey, at, model):
    w, rho = model
    return float(F(w @ hog.compute(grey, winStride=(8, 8), locations=(at,)).ravel() - rho))


def cased(picture, offset, model):
    """How much the rim looks like a dive case's to the classifier of X5 and X4 Air, above 0 it is one (`classify_on_belt`)"""
    return _score(HOG, cv2.resize(_rim(picture, lens.parse(offset)[1], False), (400, 36), interpolation=cv2.INTER_LINEAR), (0, 2), model)


def cased_x4(picture, offset, model):
    """The same for X4, on strips of the cube face below the camera (`SVMClassify::Classify`)"""
    h, w = picture.shape[:2]
    strips = [coolingshell.band(picture, coolingshell.face(l, 190, 100, i == 0, 0.)[y:y + 16]) for i, (l, y) in enumerate(zip(lens.parse(offset), (48, 36)))]
    grey = np.vstack(strips[::-1])
    return _score(FACE_HOG, grey, (2, 0), model) if grey.mean() >= 2 else -np.inf


@dataclass
class Found:
    """kind: the SDK's number, 0 for nothing. by: the clip's "note", the "sensor", the "pictures", or None. lacks: what could not be looked at.
    scores: of the classifier for each picture, above 0 is a dive case"""
    kind: int = 0
    by: str = None
    lacks: str = None
    scores: tuple = ()

    @property
    def name(self):
        """One of accessory.TYPES, or None"""
        return NAMES.get(self.kind)

    @property
    def how(self):
        return {"note": "as the clip notes", "sensor": "as the camera's sensor noted", "pictures": "as the clip's pictures show"}.get(self.by, "")


NAMES = {**{v: k for k, v in accessory.TYPES.items()}, 15: "nd-filter", 16: "nd-filter", 21: "nd-filter", 19: "dive-case-air", 20: "dive-case-water"}
SENSOR = {1: 11, 2: 12, 5: 0, 6: 0, 7: 0, 8: 0}                              # GetMetaAccessoryTypeByHall; anything else leaves it open
NOTE = {1: 11, 3: 10, 4: 11, 5: 12, 6: 13, 7: 14, 8: 15, 9: 16, 10: 10, 11: 9}             # GetMetaAccessoryType, by offset_state
AIR_NOTE = {**NOTE, 3: 20, 7: 21, 8: 21, 9: 21}
HAS = {"X4": (9, 10, 11, 12, 13), "X5": (9, 10, 11, 12, 14, 15, 16), "X4 Air": (11, 12, 19, 20, 21), "X6": (9, 10, 11, 12)}       # Supported...Accessories
CASES = 9, 10, 19, 20
LACKS = "not looked for a dive case: that takes the MediaSDK's classifier; set INSTANT_SDK to its folder"


def found(clip):
    """What was in front of the lenses, decided as the SDK does (`DetectedAccessoryType`)"""
    if not hasattr(clip, "_front"):
        clip._front = _found(clip)
    return clip._front


def front(clip, name=None):
    """The number for clip.accessory. name: as --accessory has it"""
    return found(clip).kind if name in (None, "auto") else 0 if name == "none" else accessory.number(name, clip.camera)


def _found(clip):
    if clip.camera not in HAS:
        return Found()
    state = clip.meta.get("offset_state", 0)
    note = (AIR_NOTE if clip.camera == "X4 Air" else NOTE).get(state, 0)
    note = note if note in HAS[clip.camera] else 0
    if clip.camera == "X4":
        return _seen(clip, state) if note == 13 else Found(note, "note" if note else None)
    sensor = SENSOR.get(clip.meta.get("guard_detected_type"))
    if sensor:
        return Found(sensor, "sensor")
    if sensor is None or note in CASES:
        return _seen(clip, state)
    return Found(note, "note" if note else None)


def pictures(clip):
    """BGR, both lenses side by side: a photo itself, or up to three that the camera stored in the clip (`GetFramesForAlgorithm`)"""
    if clip.photo:
        p = cv2.imdecode(np.fromfile(clip.path, np.uint8), cv2.IMREAD_COLOR)
        return [] if p is None else [p]
    try:
        stored = [coolingshell._bgr(*p) for p in coolingshell.pictures(clip)]
    except (NotImplementedError, ValueError, struct.error):                                # another form, or cut off
        stored = []
    return stored or samples(clip)


def samples(clip):
    """Frames instead, for clips without pictures of a known kind: the key frames before a tenth, half and nine tenths of the clip, in the colours
    that FFmpeg gives when nobody tells it the matrix (`ExtractVideoSamples`)"""
    out = []
    for part in (.1, .5, .9):
        both = [subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-threads", "1", "-skip_frame", "nokey", "-noaccurate_seek", "-ss", f"{int(int(clip.duration * 1000) * part)}ms", "-i", str(clip.path), "-map", f"0:v:{t}", "-frames:v", "1", "-fps_mode", "passthrough",
                                "-vf", "scale=in_color_matrix=bt601:flags=fast_bilinear", "-pix_fmt", "bgr24", "-f", "rawvideo", "-"], capture_output=True).stdout for t in (1, 0)]
        w, h = clip.size
        if all(len(b) == w * h * 3 for b in both):
            out.append(np.hstack([np.frombuffer(b, np.uint8).reshape(h, w, 3) for b in both]))
    return out


def _seen(clip, state):
    """`AlgDetectedAccessoryType` with `RunAlgoForProtector`"""
    if clip.camera == "X6" or clip.camera == "X4 Air" and state in (10, 11):                # the SDK has nothing to tell these by
        return Found()
    pics = pictures(clip)
    if not pics:
        return Found()
    through = lambda kind, state=0: accessory.convert(meta.offset(clip.meta), clip.camera, kind, state)
    if clip.camera == "X5" and state in (10, 11):
        kind, scores, lacks = _wet_x5(pics[0], through), (), None
    else:
        model, lacks = _classifier(clip)
        kind, scores = (_vote_x4 if clip.camera == "X4" else _vote)(pics, through, model) if model or clip.camera == "X4" else (0, ())
    if kind and clip.camera == "X4 Air":
        kind += 10                                                                         # numbers of its own for the same cases
    return Found(kind, "pictures" if kind else None, lacks, () if lacks else scores)


def _classifier(clip):
    """(weights, offset) from the SDK's folder, or None and what is wrong. The SDK goes on without its file too, and tells no dive case then"""
    name, hog = ("79e7d25b.xml", FACE_HOG) if clip.camera == "X4" else ("761dd84e.xml" if clip.meta.get("torch_mode") else "2780de8f.xml", HOG)
    try:
        folder = coolingshell.models("cameraaccessory", "")
    except (ValueError, OSError):
        return None, LACKS
    try:
        w, rho = coolingshell._model(name, folder)
    except (OSError, SyntaxError, AttributeError, ValueError):                             # not there, not XML, not a classifier
        w, rho = np.zeros(0), 0.
    if len(w) != hog.getDescriptorSize() or not np.isfinite([*w, rho]).all():
        return None, f"not looked for a dive case: {name}, the MediaSDK's classifier, is missing or damaged in {folder}"
    return (w, rho), None


def _wet_x5(picture, through):
    """The clip already says dive case; is it in water? (`detect_under_water`, the first picture only)"""
    if not WET > blueness(picture, through(11)):
        return 9
    wet, dry = (belts(picture, through(k, 10)) for k in (10, 9))
    return 9 if nearer(wet[:2], dry[:2], len(wet[0]) // 2, either=True) == (1, True) else 10


def _vote(pics, through, model):
    """X5 and X4 Air: a dive case or nothing (`compareOffsetWithStreamImgVoteImplOnInvisibleDiveColorPrior`)"""
    bare = through(11)
    scores, wet = tuple(cased(p, bare, model) for p in pics), 0
    for p, s in zip(pics, scores):
        if s > 0 and WET > blueness(p, bare):
            one, two = (belts(p, through(k)) for k in (10, 9))
            wet += nearer(one[:2], two[:2], 0, either=True) != (1, True)
    if 2 * sum(s > 0 for s in scores) <= len(scores):
        return 0, scores
    return 10 if wet > 0 else 9, scores


def _most(votes, sums):
    """The choice with the most votes; of two with as many the one that agreed better, then the first"""
    top, mean = 0, [s / n if n else 0 for s, n in zip(sums, votes)]
    for i, n in enumerate(votes):
        if n > votes[top] or n == votes[top] and mean[i] > mean[top]:
            top = i
    return top


def _vote_x4(pics, through, model):
    """X4 whose clip says guard AS: a dive case, else guard AS or nothing (`compareOffsetWithStreamImgVote`)"""
    guard = through(12)
    scores = tuple(cased_x4(p, guard, model) if model else -np.inf for p in pics)
    dive, guards, wet, water, sure = [Counter(), Counter()], [Counter(), Counter()], 0, 0, False
    for p, score in zip(pics, scores):
        b = [belts(p, o) for o in (through(0), guard)]
        vote = 0, 1.
        if score > 0:
            vote, in_water, clear = _dive_x4(b + [belts(p, through(k)) for k in (10, 9)])
            water, sure = water + in_water, sure or clear
        wet += bool(WET > blueness(p, guard))
        for (n, total), (i, v) in ((dive, vote), (guards, _guard_x4(b + [belts(p, through(11))]))):
            n[i], total[i] = n[i] + 1, total[i] + v
    most = lambda n, total: _most([n[i] for i in range(4)], [total[i] for i in range(4)])
    if most(*dive):
        return 10 if (water if sure else wet) > 0 else 9, scores
    return 13 if most(*guards) else 0, scores


def _dive_x4(b):
    """b: the belts bare, behind guard S, in the case in water and in air. ((2 for the case, how well it agrees), whether they agree best in water,
    whether the moves were sure) (`compareOffsetWithStreamImgVoteImplOnInvisibleDive`)"""
    s, far = [alike(*x) for x in b], len(b[0][0]) // 2
    top = int(np.argmax(s))
    if top > 1 and s[top] - s[0] > .1 and s[top] - s[1] > .1:
        return (2, s[top]), top == 2, False
    wins, clear = {}, {}
    for case in (2, 3):
        for other in (0, 1):
            i, ok = nearer(b[case][:2], b[other][:2], far, either=True)
            wins[case, other], clear[case, other] = (case, other)[i] if i >= 0 else top, ok
        if case == 2 and wins[2, 0] == wins[2, 1] == 2:
            return (2, s[2]), False, clear[2, 0] or clear[2, 1]
    sure = any(clear[k] and wins[k] == k[0] for k in wins)
    if all(wins[3, i] == 3 and clear[3, i] for i in (0, 1)):
        return (2, s[3]), False, sure
    return (0, s[0]), False, sure


def _guard_x4(b):
    """b: the belts bare and behind guards S and A. (3 for a guard, how well it agrees) (`compareOffset`)"""
    s, far = [alike(*x) for x in b], len(b[0][0]) // 2
    top = int(np.argmax(s))
    closer = lambda i, j: (i, j, top)[nearer(b[i][:2], b[j][:2], far, strict=True)[0]]
    if top == 0:
        return 0, s[0]
    one, two = sorted(range(3), key=lambda i: (s[i], i))[:0:-1]
    if F(.1) > abs(s[one] - s[two]):
        top = closer(*((one, two) if two else (0, one)))
        if one and two and F(.1) > abs(s[top] - s[0]) and s[0] > F(1e-5):
            top = closer(0, top)
    return (3 if top else 0), s[top]
