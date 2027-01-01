# Finding and following things (`finder`, `sphere`, `objects`, `track`, `steer`)

Our own, not the SDK's. Nothing here changes what `instant frames`, `video` and `photo` give.

## Use

    uv sync --extra track                         OpenVINO, which runs the networks
    uv run tools/track/models.py                  fetches the networks once: 2 GB of downloads, 300 MB stay in ~/.cache/instant/models
    uv run tools/track/models.py words            only the one that tells shadows from people, where the others are there already: 1.5 GB, 190 MB stay
    instant find clip.insv --at 12.5                 what there is in that frame, with direction and size
    instant find clip.insv --from 5 --to 40 -o clip.objects.json --picture all.jpg
                                                  everybody in that stretch, each with a whole path; a picture with boxes, outlines and names
    instant track clip.insv --at 12.5 --yaw -58 --pitch -8 --from 5 --to 40 -o keys.json
    instant video clip.insv out.mp4 --start 150 --count 1050 --view perspective --keys keys.json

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
- **A shadow is not a person** (`track.shadow`). Only a "person" whose inside is less than a sixth as bright as the lighter half of what is beside it can be one. Then
  - **colours** tell where the ground is sunlit and warm (earth, sand, dry grass): it is left out if the inside is even, of one colour, and that colour is the ground's own or, with
    a low sun, a little blue, as only the sky lights it. Black clothes have no colour of their own; faces, hands and packs make the inside mixed.
  - Where they do not, **a network that knows pictures and words** is asked (SigLIP 2, `Networks.like_shadow`): it is left out if its cut-out is more like "a shadow on the ground", in the best of five
    sentences, than like "a person", in the best of five, by more than 3.5 (`track.LIKE`). Without that network the colours decide alone.
  - Under 5 degrees nobody can tell, so there it stays a person.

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
new gets followed, who was lost is looked for among the new ones, and who is no longer seen by the finder twice, while the follower is not sure either, is taken back to where that was still so. Then it goes backwards
through the clip once, to follow each from where it was first seen, or found again, to where it came from. Two on the same thing in one frame: the less sure one is wrong there.
**Somebody lost for more than 7.5 s is not found again if others look like them** (people in the same wetsuits): then a new object starts, which is wrong less often than a
mix-up and quicker to mend.

**Marking (`track.mark`).** The first click asks the finder whether it has a name for what is there, and else takes what the follower outlines round the point, the clearest of
several sizes. Every further click, or a box, goes to the follower's network together with the outline so far.

**Keyframes (`steer.keys`).** A smooth curve goes past the directions: least squares with a price on bending, so gaps are crossed evenly and one bad direction does
little. Where the thing would get farther from the middle than `--within`, the curve is pulled closer. Near the poles the yaw counts for little, so the camera
need not spin when somebody walks through under it. Then as few keys as stay within 1.5 degrees of that curve, joined by `"move": "smooth"`, which does not stop at each key.

## Objects: the data

`src/instant/objects.py`. An object is a thing with its whole path, and plain JSON. It is kept in a file of its own beside the project,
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

**While the picture moves** (it plays, is scrubbed or steered, and for a quarter of a second after that) the shape of step 4 would change all at once half-way between two
sights. So the page draws the outlines of the next section where they are made, and until then a box: it takes steps 4 and 5 for both p and q, and each of its sides is 1 - k of
p's and k of q's, so it moves and grows without a jump. When the picture stands still the outline fades in. The switch below the list keeps it a box always, or shows nothing.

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
from instant import finder, objects, render, sphere, track, view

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
| a sight every few frames, with the network (slow; the page uses `between.py`) | `track.finer(nets, clip, obj, start, end, every=4, progress, stop)` | the same object with a sight every 4 frames |

**The same thing twice.** `suggest` and `throughout` leave out what is one of the `known` Objects, or give it back under its own id and name when they know a longer path.
`things, ids = objects.put(things, new)` puts results into a list: what has an id of the list takes that place, and what lies on another one of the list in most of the
moments that both have joins it. The name somebody gave stays, else the older one's; the longer path stays, and the other's fills its gaps. Only two that were
both given a name stay two. `ids` tells under which id each of the new ones is now.

`progress(done, of)` is called in the calling thread; done never goes back. `stop()` is asked between two pictures, and ends the call with `track.Stopped`.
What cannot be done is a `ValueError` with a sentence for people. `obj.keys` also takes `calm`, `within`, `fill` (0 to 1) and `aspect`, as `instant track` does.
`obj.told()` is the JSON of one object and `objects.Object.of(d)` reads it, so the page can send objects back as they are.
`objects.save(path, objs, clip_name, looked)` and `objects.load(path)` keep them in `NAME.objects.json`.
Or as a program of its own: `instant find ... --json` and `instant track ... --track FILE`.

**What `find`, a network that finds, has to be.** `Networks.find(picture, floor)` takes a flat RGB picture of 640 x 640 and gives [(name, score, (x0, y0, x1, y1),
outline as (n, 2) or None), ...]. Another detector only needs this one function; an object with it can be given to `track` in place of `Networks`.

## What was compared

On the user's own X4 clips, with the truth marked by eye in pictures; `tools/track/compare.py` does it again, for a further detector as well. The pictures stay outside git.

**Networks that find**, all on the same 1026 flat views of 19 moments with 125 things in them, 26 of these under 6 degrees. False: finds that are nothing, each counted once.

| from a score of 0.4 on | found | under 6 degrees | false | a view |
| --- | --- | --- | --- | --- |
| YOLOE-26n, look360's | 98 | 13 | 7 | 23 ms |
| **YOLOE-26s** | 108 | 18 | 11 | 67 ms |
| YOLOE-26m | 109 | 19 | 9 | 144 ms |
| Insta360's own `person` | 93 | 12 | 5 | 183 ms |
| Insta360's own `person_car_dog` | 100 | 18 | 155 | 53 ms |

Insta360's come from the SDK's library with the models of Studio, and are two older ones of theirs; the best it has does not run there (`docs/library-detector.md` on branch
`libdetect`). They give boxes without outlines. `person` knows only people, 114 of the 125. `person_car_dog` sees dogs in cliffs: 78 false finds are left from 0.5 on.

"m" finds one thing more than "s" for twice the time.

**The whole way of finding, look360's own page beside ours**, on 17 of these moments with 120 things. look360 leaves out people who are large in the view, as whoever holds
the camera; that is a choice of its, and most of the difference in the last column.

| | found | under 6 degrees | 6 to 25 | over 25 | false | a frame |
| --- | --- | --- | --- | --- | --- | --- |
| look360 | 56 | 8 of 26 | 26 of 53 | 22 of 41 | 1 | 6 s |
| ours | 95 | 11 of 26 | 45 of 53 | 39 of 41 | 0 | 8 s |

Where look360 is better: it followed the farthest of 037 for 2 s longer. In single frames it found two people against the light on a hill that ours misses, and it calls the two sea stacks "sea stack" and "rock in the sea", where ours
may call one of them a person.

**Shadows**, the whole way of finding with and without that rule, from 0.4 on (`compare.py find`, then `judge FOLDER runs_whole`):

| | things | found before | after | false before | after | shadows before | after |
| --- | --- | --- | --- | --- | --- | --- | --- |
| the 17 moments above | 120 | 95 | 95 | 0 | 0 | 0 | 0 |
| 16 sunny moments the rule was made on (075, 078, 031, one of 079) | 123 | 97 | 97 | 15 | 3 | 13 | 1 |
| 10 sunny moments of 9 clips held back | 99 | 79 | 79 | 0 | 0 | 0 | 0 |

The held-back moments have no shadow taken for a person, so they only show that no real person is lost. Beside them all 4530 finds called "person" in 529 frames of 17 clips were
measured: the rule calls 46 of them shadows, and by eye all 46 are. 45 are from the clips it was made on or whose frames set its last limits (075, 031, 030); an earlier, narrower
version had already caught one of the three of 030 before that clip was looked at. **At least 16 more shadows still pass**, nearly all in the low sun of 031, where they are
black without colour, just as clothes are.

**A second look by a network** (`track.shadow` since January 2027). 18 more moments of 031, 075 and 079, marked by eye before any network saw them, and the older ones again. "Colours" is the rule above
alone, "network" SigLIP 2 alone, both of them only where it is dark enough:

| shadows taken for people, from 0.4 on | people found | neither | colours | network | both |
| --- | --- | --- | --- | --- | --- |
| the 18 new moments | 133 of 133 each time | 19 | 10 | 2 | 2 |
| the 16 sunny ones | 97 of 123 each time | 13 | 1 | 2 | 0 |
| the 10 held back, and the 17 of the networks | 79 of 99, 95 of 120 each time | 0 | 0 | 0 | 0 |

(The new ones have as truth what the finder found there, so they cannot show whom it misses.) In all scans together, 2019 people of 5 degrees and more and 47 shadows, each in a cut-out of its own:
332 of the people are dark enough to be asked about, and so are all the shadows. Shadows caught before the first, second and third of these people is lost:

| | 0 lost | 1 | 2 | a look |
| --- | --- | --- | --- | --- |
| **SigLIP 2 base, 224 pixels** | 38 | 39 | 40 | 50 ms |
| SDDNet, which outlines shadows | 8 | 18 | 23 | 0.9 s, processor |
| RF-DETR medium, asked for a person | 6 | 19 | 28 | 0.5 s |
| D-FINE X, the same | 2 | 17 | 19 | 0.5 s |
| YOLO26l pose, the same | 0 | 0 | 24 | 0.14 s |
| YOLOE-26s again, 26l, 26x | 0 | 0 | 0 | 0.09, 0.2, 0.55 s |
| the colours | 26 | | | |

SSISv2, which pairs shadows with what casts them, outlined 21 of the 47 as shadows, and 2 of 80 people as well; 2.4 s a look on the processor.
With the limit from the older moments alone (1.4), 28 of the 34 new shadows went and 2 of 1799 people. 3.5 was set afterwards, with all of them in view: 27 go and nobody. Without the
question whether it is dark, the network also takes people for shadows who stand pale in haze against the light. The camera's holders, 75 of them dark enough, all stay. It needs 0.4 GB while it is loaded.
**All shadows known so far are from three hikes on one island**; on asphalt, snow or a lawn nothing has been measured.

Asking YOLOE for "shadow" and "shadow of a person" as well does not help: shadows get 0 to 0.49 for it, real people up to 0.67.

**Whole shots**, both looking at the camera's full pictures:

| | look360 | ours |
| --- | --- | --- |
| 026, four hikers | in 26 s: all four, no mix-up; two gaps of 5 and 3 s | in 47 s: all four, no mix-up; the one in front is found again after 3 s behind a rock. Also a puddle |
| 037, four people on steps | all four, no mix-up; the farthest until 22 s | all four, no mix-up; the farthest until 20 s, when they are 2.5 degrees tall |
| 043, a dozen people in the same wetsuits | 16 objects; three change from one person to another | 17 objects; no change seen. The two nearest and the one behind are whole, those farther off come in pieces |
| 055, a tumbling camera in white water | | 12 objects, at least two change person. **Not to be relied on** |
| 067, a zipline | | the holder, and both sea stacks nearly all of the 20 s, one of them named "Person 1" |
| time | 34 s for 26 s of 026, 124 s for 037, 283 s for 043 | 135 to 253 s for 47 s of 026, 94 s for 037, 342 s for 043, 89 s for 20 s of 067 |

All times are from a computer that others used at the same time, so they tell little more than the size: 3 to 10 s for a second of the clip. On 026 look360 was two to four times as fast.

**Networks that follow**, one thing at a time: SAM 2.1 tiny kept a hiker in 68 of 74 looks and found them again after they were hidden; EdgeTAM, a third of the time, kept 42 and
never found them again, and of another 10 of 77 instead of 38 of 89.

## An outline for every frame

`between.py` fills in what lies between two neighbouring sights of the same stretch, for the page that plays them. Optical flow (OpenCV's DIS) follows every part of the thing in small views
of 160 x 160 pixels that go along with it, from the sight before forwards and from the sight after backwards. Both outlines are carried along as distances from their border, and
the two are mixed by how near each sight is. So at a sight it is that sight, and nothing jumps in between. It needs no network and reads only the small copy that the page plays.

- **Nothing in the project changes.** The outlines are kept beside the clip's other caches (`between-*.json`, about 0.1 MB for a thing and 10 s); the objects' file has the same sights as before, and
  keyframes are made from those only, so the camera moves as it did.
- **In the page:** what was found is shown at once. A process of its own, at low priority, then fills in the shot, the stretch at the playhead first; the Objects tab says how far it is. It stops
  for a render, a search and another clip, and goes on afterwards where it was. No outlines are made for stretches out of sight or for sights more than 3 s apart.

What was tried, on six stretches of four X4 clips with 19 things (people near and far, vehicles, a whale): the overlap with SAM 2.1 at every frame, in the middle and at the worst 5 % of the frames;
how much of the shape changes from one frame to the next at the worst 1 %; and the seconds of work for a second of the clip and one thing, with little else running.

| | overlap | worst 5 % | shape jumps | time |
| --- | --- | --- | --- | --- |
| carried along, as before | 0.78 | 0.50 | 0.36 | 0.01 s |
| shapes blended | 0.79 | 0.52 | 0.15 | 0.06 s |
| the video's own motion vectors | 0.84 | 0.67 | 0.22 | 0.32 s |
| **flow both ways, as built** | **0.85** | **0.70** | **0.19** | **0.20 s**, reading the small copy included |
| the finder (YOLOE) every 4 frames | 0.84 | 0.51 | 0.27 | 0.43 s |
| EdgeTAM every 4 frames | 0.85 | 0.68 | 0.21 | 0.64 s |
| Cutie small every 4 frames | 0.86 | 0.67 | 0.28 | 1.29 s |
| SAM 2.1 tiny every 4 frames | 0.86 | 0.73 | 0.21 | 1.57 s |
| SAM 2.1 tiny every frame, the reference | | | 0.37 | about 8 s |

The reference is a network, too, trembles more than the flow does and sometimes loses the legs. Networks that look in between are at best a little closer to it and cost two to eight times as much.

## Where the time goes

Measured on the user's laptop with nothing else running, on 026:

| | |
| --- | --- |
| loading the networks and opening the clip | 1.5 s, once (8 s the very first time, when the networks are made ready for the chip) |
| decoding one frame of both lenses | 1 to 1.5 s, once for a frame |
| cutting out about 70 flat views | 2.5 s of processor time on three threads, beside the network |
| the finder on them | 3 s |
| **one frame altogether** | 3.4 s where the frame is known, else 5 to 6 s |
| **everybody in 3 s of clip** | 16 s: 10 pictures decoded, two looks at the whole sphere, 5 looks for each thing |
| everybody in 47 s of clip | 135 s |

With others at work on the same computer it is two to four times that. The page's helper keeps the networks, the clip and the last frame until nobody has asked for five minutes,
so what is left is the work itself. To make it faster still, `find(fine=False)` leaves out the 30 closer views of about 70 (not timed), and with them the people far away.

## What it cannot do

- A **shadow** can still be taken for a person: 5 of 47 on the marked cut-outs, mostly thin ones close beside somebody. Without the network that knows words it is 21, on grey ground and in very low sun (clip 031).
- **People who look alike** can be mixed up when one passes in front of the other, and are split into several objects when they were hidden for long.
- It looks every 0.67 s on an X4. What crosses the picture faster may be missed. In between the outline follows the picture, but cannot show what was in neither look: a leg that comes out from behind the other.
- What is under 4 degrees tall is often missed, or lost early.
- Animals are rare in the clips it was tried on: a dolphin under water was not found. A whale, dolphin or bear needs 0.7 to be believed, since rocks and jackets get 0.5.
- Two people who hug, or the holder's arm in front of somebody, may get one outline.
- A click on a small part gives the part: a second click or a box makes it the whole.

## Where the networks come from

| | licence | |
| --- | --- | --- |
| YOLOE-26s-seg, Ultralytics | AGPL-3.0 | for one's own use no matter; it would bind whoever passes instant on together with it |
| SAM 2.1 Hiera tiny, Meta | Apache-2.0 | |
| SigLIP 2 base, Google | Apache-2.0 | only its half for pictures is kept |
| OpenVINO, Intel | Apache-2.0 | runs them, on the Iris Xe or the processor |
