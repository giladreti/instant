# What to use when

Start with `instant video clip.insv out.mp4`. The defaults suit most clips, so change something only when you see one of the problems below.

## The seam

| What you see, or have | Use |
|---|---|
| Nothing special | `--stitch optflow`, the default |
| A dark line through a hand or face right at the seam | `--stitch auto`: optical flow that stops there ([why](own/auto-stitch.md)). What is that near can then look doubled or soft. `--stitch template` if a line is left |
| Things about 10 to 50 cm from the camera that double or bend | try `--stitch parallax`, and look at their edges |
| People near the seam on an X4, and the SDK is installed | `--stitch sdk-ai` can be a little better; compare one picture first |
| You need exactly the SDK's plain picture | `--plain` |

Try it on one moment before you export the whole clip. The flow builds on the frames before, so take a few:

    instant frames clip.insv try --start 100 --count 7 --stitch parallax

**Why optical flow and not a network.** On three scenes from X4 clips with lens guards, the SDK's AI stitch looked almost the same as optical flow, and it needs the SDK:

| Scene | SDK optical flow | SDK AI stitch | `parallax` |
|---|---|---|---|
| hand, very near | dark line through it | the same line | clean; here it falls back to the template stitch |
| phone in a hand | good | good | edge torn |
| thin post | bends a little | bends a little | broken |

How much the lenses still disagree at the seam, over 36 frames a clip; lower is better, but torn edges do not show in it:

| Clip | SDK optical flow | SDK AI stitch | `parallax` |
|---|---|---|---|
| X5, motorbike very near | 6.60 | 6.95 | **4.10** |
| X4, people | 8.26 | 7.47 | **7.03** |
| X6, hands and face | 2.24 | 2.22 | **2.11** |
| X4 Air | 2.08 | **2.04** | 2.14 |
| X5, indoors | **6.43** | 8.42 | 6.44 |

`parallax` also takes more than twice as long as optical flow. These are few scenes, so a clip of yours may differ.
More: [parallax](own/aiflow.md), [AI stitch](sdk/ai-stitch.md).

## The rest

| What you have, or want | Use |
|---|---|
| Lens guards or a filter | nothing: `instant` follows what the clip's notes or the camera's sensor say, and tells you. If it says nothing although guards were on, name them with `--accessory` |
| A dive case | nothing on X4; X5 and X4 Air are judged by pictures of the clip, which takes the SDK's folder in `INSTANT_SDK`. Otherwise, and on an X6, where it is never found, name it with `--accessory` |
| Flat or dull colours | `--enhance vivid`, or `natural` for less |
| Dark ground under a bright sky, or a dramatic picture | `--look hdr`, with `--look-strength 50` for less |
| Black and white | `--look bw` |
| Violet rims at bright edges | nothing, `--defringe` is on; give a number above 50 for more |
| Orange and blue rims towards the seam | nothing: `--defringe` measures the lenses and corrects them if they need it |
| Flickering lamps that you can see, and the SDK is installed | `--sdk FOLDER --sdk-deflicker`; it acts where the camera noted flicker. Off by default, as it smears whatever moves: a fan's five blades became ten pale ones |
| A milky patch that stays put while the camera moves | `--defog 100`, less if shaded ground gets too dark; clips of 24 seconds or more ([how](own/fog.md)) |
| Grain or blocks in a very narrow view | a wider view or a smaller output; [a stronger clean-up only smears](own/clean.md) |
| Flickering lamps, without the SDK | `--deflicker auto`, or `50` or `60` for the mains where you filmed; tested on simulated light only |
| A player or editor that cannot open the video of a 10 bit clip | `--no-denoise` keeps it 8 bit H.264, if nothing else that needs 10 bits is on |

These rows follow from how the options work and from our tests of each; unlike the seam, they were not compared side by side for this page.
