# The walkthrough film, in words

Made by `film/script.py` from the source; do not edit. 3:04 minutes. Times are minutes and seconds of the film; clips are the user's own X4 clips, by the number at the end of their names.

## 1. The camera: 0:00.0, 16 s

A horizon of glass in the dark is a lens; back, and it is a camera. The live picture in each glass lifts off it as a thin curved skin, a faint cone of light behind it, the rear one from behind the body; they flatten, turn to us and are two circles. Sound and motion follow as two streams.

- 0:01.8 to 0:05.4: "A camera that looks everywhere."
- 0:10.6 to 0:14.9: "Two circles. And everything it felt."

From:

- clip 075: `film/prep/lenses.py`

## 2. The lenses: 0:16.0, 10 s

A grid on both circles, pulled flat; one bends back, a lens guard slides on and the lines move; into the glass.

- 0:16.4 to 0:20.7: "Every lens bends the world its own way."
- 0:21.6 to 0:25.2: "Even the glass in front counts."

From:

- clip 075: `film/prep/lenses.py`

## 3. The shake: 0:26.0, 12 s

Shaking footage, full screen, then beside the steadied one, with the curve of the camera's strongest turn and the same curve turned round. The rows of one frame, each moved back by itself, fly apart into the stars.

- 0:28.3 to 0:32.1: "The shake was recorded, too. So undo it."
- 0:33.0 to 0:37.0: "Row by row."

From:

- clip 067: `film/prep/motion.py`

## 4. Two eyes: 0:38.0, 20 s

The circles break into points, each flies to its direction. The halves shrink to the two lenses of a drawing with one tree, which comes near and lands twice; cut to a hand that is there twice.

- 0:38.9 to 0:42.4: "Every pixel is a direction."
- 0:42.9 to 0:46.6: "Two eyes, three centimetres apart."
- 0:48.2 to 0:52.0: "What is near …"
- 0:52.2 to 0:57.7: "… appears twice."

From:

- clip 075: `film/prep/lenses.py`
- clip 086: `film/prep/seam.py`

## 5. The match: 0:58.0, 12 s

Arrows search and settle, the hand becomes one and moves; it shrinks to the middle one of three ways to join.

- 0:58.4 to 1:02.4: "Look for the match, point by point."
- 1:02.7 to 1:06.2: "And bend both sides to meet."
- 1:07.2 to 1:09.6: "Choose how they meet."

From:

- clip 086, 38.4 to 42.0 s: `instant frames VID_*_086.insv OUT --start 1150 --count 110 --size 1920x1080 --view perspective --yaw 83.4 --pitch -33 --fov 45 --no-denoise`
- clip 086, at 38.7 s: `instant frames VID_*_086.insv OUT --start 1160 --view perspective --yaw 83.4 --pitch -33 --fov 45 --size 1920x1080 --no-denoise --stitch sdk-ai`
- clip 086, at 38.7 s: `instant frames VID_*_086.insv OUT --start 1160 --view perspective --yaw 83.4 --pitch -33 --fov 45 --size 1920x1080 --no-denoise --stitch template`
- clip 086, at 38.7 s: `instant frames VID_*_086.insv OUT --start 1160 --view perspective --yaw 83.4 --pitch -33 --fov 45 --size 1920x1080 --no-denoise`
- clip 086: `film/prep/seam.py`

## 6. Light, noise, violet, fog: 1:10.0, 16 s

A line of light goes through four pictures: exposure of the two lenses, noise (seven frames, one block), violet edges, and the veil of a fogged lens over a valley, seen from a zipline.

- 1:10.4 to 1:13.6: "One lens saw the sun. The other did not."
- 1:14.1 to 1:18.8: "Noise changes. The world does not."
- 1:19.4 to 1:21.2: "Less violet."
- 1:21.8 to 1:25.7: "No fog on the glass."

From:

- clip 025, at 20.0 s: `instant frames VID_*_025.insv OUT --start 600 --no-defringe`
- clip 025, at 20.0 s: `instant frames VID_*_025.insv OUT --start 600`
- clip 031, at 236.9 s: `instant frames VID_*_031.insv OUT --start 7100 --fusion`
- clip 031, at 236.9 s: `instant frames VID_*_031.insv OUT --start 7100 --no-fusion`
- clip 038: `film/prep/noise.py`
- clip 067, 214.0 to 219.4 s: `instant frames VID_*_067.insv OUT --start 6414 --count 160 --size 1920x1080 --view perspective --yaw 27 --pitch -9 --fov 54 --defog 100`
- clip 067, 214.0 to 219.4 s: `instant frames VID_*_067.insv OUT --start 6414 --count 160 --size 1920x1080 --view perspective --yaw 27 --pitch -9 --fov 54`

## 7. The sphere closes: 1:26.0, 14 s

Hush. The halves close; through the glass into the living picture; the light; four looks, which fly together into a ball.

- 1:31.0 to 1:34.6: "Then the light."
- 1:36.9 to 1:39.0: "Or a look of your own."

From:

- clip 075, 4.7 to 15.7 s: `instant frames VID_*_075.insv OUT --start 140 --count 330 --size 5760x2880 --enhance vivid`
- clip 075, 4.7 to 9.0 s: `instant frames VID_*_075.insv OUT --start 140 --count 130 --size 5760x2880`
- clip 075, at 4.7 s: `instant frames VID_*_075.insv OUT --start 140 --enhance vivid`
- clip 075, at 4.7 s: `instant frames VID_*_075.insv OUT --start 140 --look bw`
- clip 075, at 4.7 s: `instant frames VID_*_075.insv OUT --start 140 --look hdr`
- clip 075, at 4.7 s: `instant frames VID_*_075.insv OUT --start 140`
- clip 075: `film/prep/lenses.py`

## 8. Finding and following: 1:40.0, 16 s

The ball rolls on to a path above the sea. Windows sweep over it; names; outlines that move with everybody; a walker goes behind a rock and is found again; back, until the picture is a ball. One false find is left out of the picture: `instant find` also took the shadow of a hiker for a person (Person 2).

- 1:40.3 to 1:43.7: typed `instant find clip.insv`
- 1:45.0 to 1:47.3: "Who is there?"
- 1:47.6 to 1:49.9: "Exactly where?"
- 1:51.6 to 1:54.9: "Hidden is not gone."

From:

- clip 026, 14.0 to 18.0 s: `instant frames VID_*_026.insv OUT --start 420 --count 120 --size 5760x2880`
- clip 026, 18.0 to 35.7 s: `instant frames VID_*_026.insv OUT --start 540 --count 530 --size 5760x2880`
- clip 075, at 4.7 s: `instant frames VID_*_075.insv OUT --start 140 --enhance vivid`
- clip 079, 136.5 to 142.5 s: `instant frames VID_*_079.insv OUT --start 4090 --count 181 --size 5760x2880`
- clip 079: `film/prep/find.py`
- clip 079: `film/prep/follow.py`

## 9. Where to look: 1:56.0, 40 s

The ball unrolls into the map and back; keyframes, `ease` against `smooth`; fisheye; the view tilts down and wraps the whole globe, what is left out is hatched: small world, full screen. It opens into the view that `instant track` keeps on the walker.

- 1:56.9 to 2:00.3: "Every direction, on one map."
- 2:01.6 to 2:05.0: "Film first. Aim later."
- 2:05.3 to 2:08.5: "It glides from key to key."
- 2:09.0 to 2:11.9: "Bend it wide."
- 2:12.0 to 2:18.8: typed `instant video clip.insv world.mp4 --view small-world`
- 2:20.9 to 2:24.5: "Or the whole world at once."
- 2:27.9 to 2:31.7: typed `instant track clip.insv --at 18.05 --yaw 15 --pitch -4 -o keys.json`
- 2:32.4 to 2:35.6: "Or let it follow."

From:

- clip 026, 14.0 to 18.0 s: `instant frames VID_*_026.insv OUT --start 420 --count 120 --size 5760x2880`
- clip 026, 18.0 to 35.7 s: `instant frames VID_*_026.insv OUT --start 540 --count 530 --size 5760x2880`
- clip 026: `film/prep/follow.py`
- clip 075, 4.7 to 15.7 s: `instant frames VID_*_075.insv OUT --start 140 --count 330 --size 5760x2880 --enhance vivid`

## 10. The editor: 2:36.0, 12 s

The full picture wraps itself into a small world, and that is a card of the editor, which is used live: pointed at, the small world opens and runs through the clip; a click; Play, a pull at the picture while it plays, with the globe and the line of the camera; a piece cut out; a slider of colour; left alone, the picture grows to the whole window.

- 2:36.8 to 2:38.7: "Pick."
- 2:39.5 to 2:41.7: "Steer."
- 2:42.2 to 2:44.5: "Cut."
- 2:45.3 to 2:47.4: "Colour."

From:

- clip 026, 14.0 to 18.0 s: `instant frames VID_*_026.insv OUT --start 420 --count 120 --size 5760x2880`
- clip 026, 18.0 to 35.7 s: `instant frames VID_*_026.insv OUT --start 540 --count 530 --size 5760x2880`
- clip 026: `film/prep/editor.py`
- clip 026: `film/prep/follow.py`

## 11. The end: 2:48.0, 16 s

The finished picture; the eye goes back in one move, out through the glass, and the picture is a sphere with ten rings, one for each step; they close to a point; hush; title.

- 3:00.0 to 3:03.9: "Two circles in. One film out."

From:

- clip 075, 4.7 to 15.7 s: `instant frames VID_*_075.insv OUT --start 140 --count 330 --size 5760x2880 --enhance vivid`
