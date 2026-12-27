# The walkthrough film: scene plan

The user agreed to it on 2026-12-27 and asked for object detection to be added (scene 11). Next: a still of each scene.

**Idea:** follow one frame from the camera's file to the finished film. Each step shows what is wrong without it, how it works, and the result.
**Form:** 1080p, 60 frames a second, a little over 4 minutes, short captions, music, no voice. The style is that of `inside_an_insv_v3` (dark space, a glowing sphere, one thought per
caption), but the scenes, pictures and music are new. The old film explains how look360 joins two pictures; this one shows a whole pipeline and that it is exact.
**Everything shown is real:** lens maps, seam arrows, masks and numbers come from our own code on the clip that is on screen. What is drawn larger than it is says so.
**Footage:** the user's own X4 clips from Madeira only. The X5, X6 and X4 Air clips are not theirs to show; those cameras appear by name in the numbers.

| # | Length | On screen | Captions (draft) | Feature |
|---|---|---|---|---|
| 1 | 12 s | An `.insv` file opens like a box: two round videos, the sound, a stream of motion data | "One file. Two circles, and everything the camera felt." | file, metadata |
| 2 | 16 s | A grid flies onto both discs and pulls them flat; a lens guard slides in, the lines bend, the map follows | "Every lens bends the world in its own way." "Even the glass in front of it counts." | lens maps, accessories |
| 3 | 18 s | The shaking frame beside its motion curve; the curve is turned around, the picture stands still; then the rows of one frame, each with its own turn | "The shake was recorded, too. So it can be undone." "Row by row." | FlowState, rolling shutter, direction lock |
| 4 | 14 s | Both halves close into a sphere; at the join a hand stands twice | "Two eyes, three centimetres apart." "What is near appears twice." | template stitch |
| 5 | 24 s | The strip around the join unrolls; arrows search and settle; the hand becomes one. Three small pictures: template, optical flow, AI stitch | "So look for the match, point by point." "And bend both sides to meet." | optical flow, dynamic, AI stitch |
| 6 | 10 s | One half warmer than the other; they flow into each other | "One lens saw the sun. The other did not." | image fusion |
| 7 | 18 s | Close-up of noise; blocks from neighbouring frames fly in and average; a violet edge at a branch fades | "Noise changes from frame to frame. The world does not." | denoise, defringe |
| 8 | 12 s | The canyon through a fogged lens; the veil lifts off as a layer of its own | "Fog that stays put while the world moves: it is on the lens." | fog removal |
| 9 | 12 s | The before/after line moves across the valley | "Then the light." | `enhance`, sliders, looks |
| 10 | 26 s | **The proof:** the SDK's frame and ours, laid over each other, subtracted: black. The brightness of the difference is turned up 50 times: still black. A counter of compared frames and cameras | "The same picture as the SDK's?" "Subtract them." "Zero." | exactness |
| 11 | 26 s | Many small windows sweep over the sphere and each is searched; boxes with names light up on people, a boat, a car; where two windows see the same person their boxes become one; a box tightens into the person's outline; then time runs and the outlines stay on, one walks behind a rock, the outline goes, and comes back with the same name | "It looks everywhere at once." "What is it?" "Exactly where?" "Hidden is not gone." | object detection, boxes, outlines, following |
| 12 | 26 s | The sphere, a frame on it, the flat picture beside it; keyframes, small world; then a click on one of the people just found, and the frame goes after them by itself | "Film first. Aim later." "Or let it follow." | flat views, keyframes, following with the camera |
| 13 | 24 s | The editor: folder, a card plays, timeline, steering while it plays, speed, cut, render | "Pick. Steer. Cut." | web editor |
| 14 | 14 s | The finished shot fills the screen, then the sphere again with all steps as rings around it; title | "Two circles in. One film out." | end title |

Left out of the film: what is off by default and hard to see (deflicker, `parallax`, colour spaces, photos in detail), and the locked networks themselves.
Scene 10 shows only what was compared: the frame counts are taken from the tests, and the caption names the setting (`--plain`).

**How it is made:** scenes in WebGL like the older film, drawn frame by frame, never recorded from the screen; real frames made with this project; music made by a script, so that it is ours.
Order: a still of each scene first, for the user to look at; then a rough cut with music; then the final render.

**Decided by the user** (2026-12-27, "the walkthrough is fine"): the story as it is; faces and the names Insta360 and SDK may be in it. If the film is ever shared, look at the faces again.

**Scene 11 shows only what the program really does:** boxes, names, outlines and paths come from `instant find` on the clip on screen. It is our own, with public networks on this computer, and
not the SDK's: the caption must not suggest otherwise. No white water, where people get mixed up ([tracking](tracking.md)).
