# The walkthrough film: scene plan

**Idea:** one frame on its way from the camera to the finished film. Each step shows what is wrong without it, how it works, and the result. 184 s, 1080p, 60 frames a second, music, no voice.
**Everything shown is real:** lens maps, arrows, blocks, outlines and numbers come from our own code on the clip that is on screen. What is drawn larger than it is says so.
**Form:** one journey, as far as it goes: a scene ends in a move that the next one goes on with. Slow holds on the great pictures, fast flights between, cuts and hits on the music, a hush before the sphere closes
and before the title. Motion blur, depth of field, grain and a vignette; none of them where a picture is to be judged. One thought per caption.
**Footage:** the user's own X4 clips from Madeira only.

| # | From, length | On screen | Captions | Feature |
|---|---|---|---|---|
| 1 | 0:00, 16 s | A horizon of glass in the dark; it is a lens; back, and it is a camera. Its two live circles come out of the lenses, sound and motion as two streams | "A camera that looks everywhere." "Two circles. And everything it felt." | file, metadata |
| 2 | 0:16, 10 s | A grid on both circles, pulled flat; one bends back, a lens guard slides on, the lines move; into the glass | "Every lens bends the world its own way." "Even the glass in front counts." | lens maps, accessories |
| 3 | 0:26, 12 s | A zipline ride: the swinging frame, full screen, then beside the still one with its curve and the curve turned round; the rows of one frame, each moved back by itself, fly apart | "The shake was recorded, too. So undo it." "Row by row." | FlowState, rolling shutter |
| 4 | 0:38, 20 s | The circles break into points, each flies to its direction; the halves shrink to the two lenses of a drawing with one tree, which comes near and lands twice; cut to a hand that is there twice | "Every pixel is a direction." "Two eyes, three centimetres apart." "What is near … appears twice." | template stitch |
| 5 | 0:58, 12 s | Arrows search and settle, the hand becomes one and moves; it shrinks to the middle one of three ways to join | "Look for the match, point by point." "And bend both sides to meet." "Choose how they meet." | optical flow, AI stitch |
| 6 | 1:10, 16 s | A line of light goes through four pictures: exposure, noise (seven frames, one block), violet edges, the veil of a fogged lens | "One lens saw the sun. The other did not." "Noise changes. The world does not." "Less violet." "No fog on the glass." | fusion, denoise, defringe, defog |
| 7 | 1:26, 14 s | Hush. The halves close; through the glass into the living picture; the light; four looks, which fly together into a ball | "Then the light." "Or a look of your own." | `enhance`, looks |
| 8 | 1:40, 16 s | The ball rolls on. `instant find`: windows sweep over the sphere; names; outlines; a walker goes behind a rock and is found again; back, until the picture is a ball | "Who is there?" "Exactly where?" "Hidden is not gone." | objects, following |
| 9 | 1:56, 40 s | The ball unrolls into the map and back; keyframes, `ease` against `smooth`; fisheye; the view tilts down and wraps the whole globe, what is left out is hatched: small world, full screen; `instant track`: the view goes after the walker | "Every direction, on one map." "Film first. Aim later." "It glides from key to key." "Bend it wide." "Or the whole world at once." "Or let it follow." | flat views, keyframes, following |
| 10 | 2:36, 12 s | The full picture was a card of the editor, which is used live: a click, Play, a pull at the picture, a piece cut out, a slider | "Pick." "Steer." "Cut." "Colour." | web editor |
| 11 | 2:48, 16 s | The finished picture; back, and it is the sphere with ten rings, one for each step; they close to a point; hush; title | "Two circles in. One film out." | end title |

Left out: what is off by default and hard to see (deflicker, `parallax`, colour spaces, photos in detail), `--stitch auto`, and the locked networks themselves.

## Who decided what

**The user, 2026-12-27:** the story; object detection is in it; faces and the names Insta360 and SDK may be in it.
**The user, 2026-12-28, after the first stills:** the camera of the older film (`inside_an_insv_v3`) instead of the box; the comparison with the SDK is out ("not an interesting feature"); small world is shown on the sphere, too.
Asked whether something of the older film was missing. Later that day: the music and everybody in the pictures are fine; "as cinematic as possible - astra 6.3 release video like". From that film only the craft: pace, camera moves, flights
between scenes, typed requests; none of its scenes, words or sounds.
**The session that leads the work, 2026-12-28:** taken over from the older film because true for `instant`: every pixel is a direction, the tree and the two lenses, the wide view, the gliding path, the sphere unrolled. Not taken, because `instant` does not do it: the
blend in five layers, the cut along the seam, filling the gap under water. Shorter fog and fusion, closer to the editor, moving footage, about three minutes.
**While making it:** "seen twice, counted once" is out, for time. `ease` instead of straight joins against `smooth`, because `ease` is what one gets without asking.

**The user, 2026-12-29, after the first rough cut:** another clip for the fog, "maybe use the zipline clip" (067); outlines that go with their person in every frame, not every couple of seconds; the film, its words and its program go into git.
**The session that leads the work, the same day:** a stretch above water for the shake, with a horizon; mark on the ball what a small world leaves out; one flight through stars instead of three; the editor really used instead of stills.

**Scene 8 shows only what the program does:** names, outlines and paths come from `instant find` and `instant track` on the clips on screen. It is our own, with public networks on this computer, not the SDK's. No white water, where people get mixed up ([tracking](tracking.md)).
The commands typed on screen exist and were run as they stand, with `clip.insv` for the clip's name.
If the film is ever shared, look at the faces again.

**How it is made:** [film/README.md](../film/README.md). Stills first, then a rough cut with music, then the final render.
