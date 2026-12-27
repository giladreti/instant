# Finding and following things (`finder`, `sphere`, `objects`, `track`, `steer`)

Our own, not the SDK's. Nothing here changes what `insv frames`, `video` and `photo` give.

## Use

    uv sync --extra track                         OpenVINO, which runs the networks
    uv run tools/track/models.py                  fetches the networks once: 442 MB of downloads, 110 MB stay in ~/.cache/insv/models
    insv find clip.insv --at 12.5                 what there is in that frame, with direction and size
    insv find clip.insv --from 5 --to 40 -o clip.objects.json --picture all.jpg
                                                  everybody in that stretch, each with a whole path; a picture with boxes, outlines and names
    insv track clip.insv --at 12.5 --yaw -58 --pitch -8 --from 5 --to 40 -o keys.json
    insv video clip.insv out.mp4 --start 150 --count 1050 --view perspective --keys keys.json

`--yaw` and `--pitch` may point at anything, also at what `find` has no name for. `--fill 40` adds a zoom that keeps the thing at 40 % of the
picture's height. `--calm` and `--within` set how evenly the camera moves and how far off the middle that may leave the thing. `--track FILE`
writes where the thing was, with outlines. `--box 10x20` says that the thing fills that many degrees, where a direction alone leaves unclear what is meant.
**The options that change directions must be those of the video**: `--no-flowstate`, `--direction-lock`, `--accessory`, `--plain`.

## The problem

A camera that sees everything still has to be pointed. By hand that is a keyframe every second or two for whoever moves. Three things make it
harder on a sphere than in an ordinary video: things cross the seam behind the camera and pass over the poles, where yaw means nothing; most of them
are a few degrees tall; and nobody ever leaves the picture, so whoever is gone was covered and will come out again somewhere.

## How it works

**Looking (`sphere`).** The decoded lens pictures are looked at directly, through the stitch's own lens maps, FlowState and rolling shutter
correction, as flat views of any direction and width. So directions are those of the finished video, there is no panorama with a seam or a
stretched pole, and small things have all the pixels the lens gave them. Frames can be read in any order; keyframes alone are decoded where they do.

**Finding (`track.find`).** 24 views of 60 to 90 degrees cover the sphere, 30 of 32 degrees go once more round the horizon for what is small. What a view cut, what
is not a person and what is uncertain is looked at again in a view made for it, and only stays if it is found there, too. Finds of neighbouring
views are one thing when their outlines cover each other. Some rules come from what went wrong on real clips:

- To the network a rock in the sea is a whale, a bear or a person, and nearly as much "rock in the sea" and "sea stack", which it is asked for as well. Where one of
  those has more than 0.3 of the name's score, it is a shape and has no name.
- **Shapes** are what stands apart: the colours differ from a ring round it by 2.8 times what the ring differs in itself, in the first view and in one of its own. The
  measure and the number are look360's.
- **The camera holder** is the person at the bottom of the camera's body, where the stick is; that direction is known from the stabilisation (look360's rule). Seen from
  above a helmet is a "kite" to the network, so there an animal's name counts as a person.
- What is more than 100 degrees large is the holder as well, and what lies in it is their clothes and hands, not somebody else.

**Following (`track.Follower`).** A video segmentation network gets a view that always points at where the thing should be and always shows it at the
same size, so to the network it hardly moves. It remembers how the thing looked when it was marked, twice since when it was certain, and in the last four good pictures, and draws its
outline in the new one. That outline is believed if

- the network rates it well and says that there is something at all,
- its colours are the thing's,
- its size and place are where it can have got to in that time. What looks large is near and can get farther.

Only good pictures are remembered: one wrong one, and it would follow that from then on.

**Lost.** First the frames in between are looked at, in case it was only quick. Then it is looked for round the last place, in a circle that grows with time: by the
finder where it has a name for the thing, else by the follower itself. The three most similar places get a view of their own and have to pass the same tests, more
strictly. **If two places are equally good and neither is where it was, it stays lost.**

**Both ways.** From the marked frame it goes to the end and then, afresh, to the beginning. It looks at the keyframes (0.67 s apart on an X4) and at more where the
thing turned or sped up; cameras with rarer keyframes get a look every 0.7 s.

**Everybody (`track.everyone`).** Whatever is found in the first frame is followed forward, the holder by the rule above. Every 4 s the whole sphere is looked at again: who is
new gets followed, who was lost is looked for among the new ones, and who is no longer seen by the finder twice is taken back to where that was still so. Then it goes backwards
through the clip once, to follow each from where it was first seen, or found again, to where it came from. Two on the same thing in one frame: the less sure one is wrong there.
**Somebody lost for more than 7.5 s is not found again if others look like them** (people in the same wetsuits): then a new object starts, which is wrong less often than a
mix-up and quicker to mend.

**Marking (`track.mark`).** The first click asks the finder whether it has a name for what is there, and else takes what the follower outlines round the point, the clearest of
several sizes. Every further click, or a box, goes to the follower's network together with the outline so far.

**Keyframes (`steer.keys`).** A smooth curve goes past the directions: least squares with a price on bending, so gaps are crossed evenly and one bad direction does
little. Where the thing would get farther from the middle than `--within`, the curve is pulled closer. Near the poles the yaw counts for little, so the camera
need not spin when somebody walks through under it. Then as few keys as stay within 1.5 degrees of that curve, joined by `"move": "smooth"`, which does not stop at each key.

## Objects: the data

`src/insv/objects.py`. An object is a thing with its whole path, and plain JSON. It is kept in a file of its own beside the project,
`NAME.objects.json`, not in the keyframes. **Version 1:**

```json
{"version": 1,
 "clip": "VID_20250101_120000_00_026.insv",
 "looked": {"flowstate": true, "lock": false, "accessory": null, "plain": false},
 "objects": [
  {"id": "k3f9a2", "name": "Camera holder", "kind": "person", "holder": true, "by": "found", "score": 0.93,
   "seen": [[0.0, 26.1], [29.7, 46.9]],
   "sights": [
    {"time": 0.0, "yaw": -150.2, "pitch": -71.0, "width": 38.5, "height": 51.2,
     "outline": [[-171.3, -60.1], [-168.0, -58.4]], "more": [[[-120.0, -50.0], [-121.0, -52.0], [-119.0, -51.0]]], "rough": true}]}]}
```

| key | |
| --- | --- |
| `looked` | the options the directions belong to. A stitch with others shows things elsewhere |
| `id` | stays when the name changes |
| `name` | for people, may be changed: "Person 2", "Camera holder" |
| `kind` | what the finder calls it: person, dog, boat ... `shape` for something that only stands apart, `thing` for something marked by hand |
| `holder` | whoever holds the camera; left out for others |
| `by` | `found` or `marked` |
| `score` | how sure the finder was, 0 to 1, at its best moment |
| `seen` | the stretches, in seconds of the clip, in which it is in sight. **Outside them nothing is drawn** |
| `sights` | in order of time, each inside one of the stretches; every stretch has at least one |
| `yaw`, `pitch` | the middle of the thing, degrees, as in a keyframe: yaw to the right, pitch up, (0, 0) the middle of the panorama |
| `width`, `height` | degrees, of the upright box round it in a view that looks at its middle |
| `outline` | corners of its largest piece as [yaw, pitch], closed, 3 to 48 of them. Always there |
| `more` | further pieces, each like `outline`; left out where there are none |
| `rough` | true where the outline is only a box; left out else |

Sights are about 0.67 s apart (the X4's keyframes), closer where something is quick, and farther apart where the ones between would add nothing.

**What to draw at the time t**

1. Take the stretch of `seen` with from <= t <= to. None: draw nothing.
2. Of the sights in that stretch take p, the last with time <= t, and q, the first after it. Where one is missing use the other alone, as it is.
3. k = (t - p.time) / (q.time - p.time). The middle m is the part k of the way from p's middle to q's on the great circle; the size s is
   p's max(width, height) to the power 1 - k times q's to the power k.
4. Take the outline of the nearer sight, n = p for k < 0.5, else q. Turn every corner by the rotation that brings n's middle to m by the shortest way, then multiply its
   distance (an angle) from m by s / max(n.width, n.height).
5. The outline on the screen is those corners through the view's projection. **The box in the view is the least and greatest x and y of them**, cut to the picture. Corners
   behind the camera are left out; with fewer than 2 in the picture nothing is drawn.

In Python `objects.at(list_of_objects, t)` does 1 to 4 and `objects.box(view, size, outline)` 5. In JavaScript:

```js
const D = Math.PI / 180, dot = (a, b) => a[0]*b[0] + a[1]*b[1] + a[2]*b[2], cross = (a, b) => [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]];
const dir = (yaw, pitch) => [Math.sin(yaw*D)*Math.cos(pitch*D), Math.sin(pitch*D), -Math.cos(yaw*D)*Math.cos(pitch*D)];     // right, up, back
const angle = (a, b) => Math.atan2(Math.hypot(...cross(a, b)), dot(a, b));
function way(a, b, k) {                                    // the part k of the way from a to b, also beyond b
  const w = angle(a, b); if (w < 1e-6 || w > 3.1) return a;
  const x = Math.sin((1-k)*w) / Math.sin(w), y = Math.sin(k*w) / Math.sin(w); return a.map((v, i) => x*v + y*b[i]);
}
function carry(v, a, b) {                                  // v turned as a is to get to b
  const c = cross(a, b), d = dot(a, b), e = dot(c, v) / (1 + d), f = cross(c, v); return d < -0.999 ? v : v.map((x, i) => d*x + f[i] + e*c[i]);
}
function boundary(o, t) {                                  // -> {middle, pieces: [[direction, ...], ...]} or null
  const s = o.seen.find(s => s[0] <= t && t <= s[1]); if (!s) return null;
  const there = o.sights.filter(x => s[0] <= x.time && x.time <= s[1]);
  let p = there.filter(x => x.time <= t).pop(), q = there.find(x => x.time > t); p = p || q; q = q || p;
  const k = p === q ? 0 : (t - p.time) / (q.time - p.time), n = k < .5 ? p : q, size = x => Math.max(x.width, x.height);
  const at = dir(n.yaw, n.pitch), middle = way(dir(p.yaw, p.pitch), dir(q.yaw, q.pitch), k), grow = size(p)**(1-k) * size(q)**k / size(n);
  return {middle, pieces: [n.outline, ...(n.more || [])].map(l => l.map(c => way(middle, carry(dir(...c), at, middle), grow)))};
}
```

## Calling it (web page, project file)

```python
from insv import finder, objects, render, sphere, track, view

why = finder.missing()                                   # "" or a sentence for people, with the command that helps
nets = finder.Networks()                                 # once: loading takes some seconds. One call at a time: keep it in one thread, or behind a lock
clip = sphere.Clip(render.Clip.open(path, ...), stabilise=flowstate, lock=direction_lock)       # once per clip and options; keeps the last frame, so that clicks answer fast
```

| the page's button | call | gives |
| --- | --- | --- |
| Suggest in this frame | `track.suggest(nets, clip, at, shapes=True, known=objs, stop=None)` | the new Objects, each with one sight |
| Find everyone in this shot | `track.throughout(nets, clip, start, end, shapes=True, known=objs, progress=None, stop=None)` | the new Objects, with their paths |
| Mark one myself, first click | `track.mark(nets, clip, at, clicks=[(yaw, pitch, True)], known=objs)` | an Object with one sight |
| ... a further click, Alt-click | `track.mark(nets, clip, at, clicks=[all so far], was=obj)`, with False in the third place for what does not belong to it | the same object (id, name), new outline |
| ... a box dragged round it | `track.mark(nets, clip, at, box=[(yaw, pitch) of the four corners], known=objs)`; then clicks as above, with `was` | an Object |
| track shot | `track.follow(nets, clip, obj, at, start, end, progress, stop, seen)` | the same object with its path. Not needed for what `throughout` found |
| small picture | `track.picture(clip, obj, at=None, size=160)` | JPEG bytes |
| aim | `obj.aim(at)` | one keyframe without a `move` |
| follow from the playhead on | `obj.keys(at, end)`, `end` being the end of the stretch of `seen` that `at` is in | keyframes for `view.path` |
| the whole shot | `obj.keys(start, end)`; the camera travels on over the gaps | keyframes |
| "bring it to the middle" off | `obj.keys(start, end, keep=(at, view.View(...)))` with the view at the playhead | keyframes |
| rename | set `obj.name` | |
| drawing | `objects.at(objs, t)`, or `boundary` above from the plain data | |
| an outline that sits while it plays | `track.finer(nets, clip, obj, start, end, every=4, progress, stop)` | the same object with a sight every 4 frames |

`progress(done, of)` is called in the calling thread; done never goes back. `stop()` is asked between two pictures, and ends the call with `track.Stopped`.
What cannot be done is a `ValueError` with a sentence for people. `obj.keys` also takes `calm`, `within`, `fill` (0 to 1) and `aspect`, as `insv track` does.
`obj.told()` is the JSON of one object and `objects.Object.of(d)` reads it, so the page can send objects back as they are.
`objects.save(path, objs, clip_name, looked)` and `objects.load(path)` keep them in `NAME.objects.json`.
Or as a program of its own: `insv find ... --json` and `insv track ... --track FILE`.

**What `find`, a network that finds, has to be.** `Networks.find(picture, floor)` takes a flat RGB picture of 640 x 640 and gives [(name, score, (x0, y0, x1, y1),
outline as (n, 2) or None), ...]. Another detector only needs this one function; an object with it can be given to `track` in place of `Networks`.
