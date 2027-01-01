# Voices, wind and everything else (our own)

    instant video clip.insv out.mp4 --sound-wind 0 --sound-rest 30

`soundclean`. Three levels, 0 to 200, for what is in the clip's own sound: `--sound-voices`, `--sound-wind` and `--sound-rest`. 100 is as recorded and the default. With all three at 100 the sound is the SDK's, sample for sample, and nothing of this runs.
In a [project](../projects.md#options) each shot can have its own. In the editor they are in the Sound tab, and heard while the clip plays.

It needs a network that is fetched once: `uv sync --extra sound`, then `uv run tools/sound/model.py` (on Windows double-click **Set up cleaning the sound**). That is a download of 45 MB for the network and some 300 MB for the tools that convert it. 27 MB stay, and nothing of a clip ever leaves the computer.

## How

1. **Voices** are found by TUSS, a network that separates sound into what it is asked for. It hears 6 seconds at a time, every 5 seconds from the start of the clip, and one piece fades into the next. So a shot sounds the same wherever it begins.
   What it finds is kept in `~/.cache/instant`, so that other levels are quick.
2. **Wind** is arithmetic on what is left: below 800 Hz (fading in from 800 down to 400) whatever is more than 6 dB louder than the sound from 800 to 2500 Hz. Rumble and motors are that, too, and count as wind.
3. **Everything else** is what then remains: water, steps, music, the hiss of wind.
4. The three are added up with their levels. Together they are exactly the recording, so nothing is lost that was not turned down. Where louder parts would clip, the sum is turned down softly.

All this comes before cuts, speed, fades, the shot's level and [music](music.md). Where a camera writes the same sound on both channels it is worked out once; real stereo takes twice as long.

## While the editor plays

When one of the three leaves 100, the server looks for the voices of that shot in the background, round the playhead first, and keeps them where a render finds them. It stops when the page no longer asks. Until the seconds round the playhead are there, the video is heard as recorded.
Then the page fetches voices, wind and the rest in pieces of 5 seconds, by the numbers of clip and piece, and holds about six of them. A small player of our own (`page/parts.js`) adds them up at their levels, so a slider is heard at once, and the video is silent meanwhile.

At normal speed the samples are those of a render, but for the limiters and the coding; `tests/test_live_sound.py` compares them, also where pieces meet. At other speeds, and when the clocks of sound and picture drift apart, the player jumps now and then to the place nearby that fits best
and fades over within 10 ms, which keeps the pitch. ffmpeg does much the same in a render, but not with the same samples. It keeps within 20 ms of the picture, more at speeds above 1. After a cut or a click on the timeline there can be a short gap, as with the video's own sound.

## What the recordings are like

The X4 and X4 Air clips here have one stereo track with the same sound on both sides, AAC at about 190 kbit/s. So wind cannot be told by comparing microphones. The camera has filtered wind itself: above 1 to 3 kHz there is next to nothing left in windy clips, and what disturbs is rumble from 20 to 300 Hz.

## Choosing

Speech ([EARS](https://github.com/facebookresearch/ears_dataset)) mixed with real noise without speech from clips, equally loud and 8 dB louder than it, and coded as the camera does: 16 mixtures, and 6 more with a song. Higher is better for PESQ (1 to 4.6), ESTOI (0 to 1) and SI-SDR (dB).
Lost: moments of speech that came out more than 10 dB too quiet.

| | PESQ | ESTOI | SI-SDR | lost | with a song: PESQ | ESTOI | seconds for one of sound |
|---|---|---|---|---|---|---|---|
| as recorded | 1.11 | .450 | 1.3 | | 1.06 | .364 | |
| high-pass at 150 Hz | 1.16 | .454 | 3.0 | 0 % | 1.09 | .365 | |
| [DeepFilterNet 3](https://github.com/Rikorose/DeepFilterNet) | 1.82 | .656 | 10.0 | 6.1 % | 1.48 | .579 | 0.4 |
| [DPDFNet-2](https://github.com/ceva-ip/DPDFNet), 48 kHz | 2.17 | .705 | 12.2 | 2.7 % | 1.69 | .644 | 0.5 |
| DPDFNet-8, 48 kHz | 2.20 | .722 | 12.7 | 2.4 % | 1.79 | .673 | 1.1 |
| [Bandit Plus](https://github.com/ZFTurbo/Music-Source-Separation-Training) | 1.97 | .675 | 9.8 | 14.4 % | 1.62 | .636 | 2.5 |
| **[TUSS medium](https://github.com/merlresearch/unified-source-separation)** | **2.24** | .715 | **13.3** | **1.5 %** | **1.96** | **.685** | 4.7 |
| as `instant` has it: voices alone | 2.19 | .714 | 13.3 | 1.5 % | 1.94 | .680 | 0.8 to 1.1 |
| `--sound-wind 0` | 1.24 | .557 | 7.5 | 0 % | 1.10 | .443 | as above |
| `--sound-wind 0 --sound-rest 20` | 1.74 | .665 | 12.7 | 0.5 % | 1.46 | .598 | as above |

Times are from the processor of a laptop, an i7-1165G7, that was busy with other things. OpenVINO, and leaving out what finds music, made TUSS quicker; the graphics chip took 1.2. It needs about 700 MB of memory. TUSS won because it loses the least speech and is the best by far with music; DPDFNet-2 is the one to take if speed ever matters more.
Not in the table: Inworld's voice isolator (20 seconds for one of sound) and Bandit v2 (its download page turns programs away). Nothing was trained; a network trained on noise of such cameras may do better.

On 15 seconds of 13 real clips, where no answer is known, a voice detector (Silero) heard speech before and after, with the voices alone: 89 % of the moments with speech before had it after as well. Of all moments 29 % had speech before and 37 % after, as it stands out more
or as something was taken for a voice. So with the other two levels at 0 some speech may be missing; that is why we advise 20 to 30.

## What it cannot do

- The method was chosen by numbers. One person has listened to nine short scenes since, and liked them.
- In loud wind a voice comes back dull, as the camera has cut its high tones, and some syllables go. Everything else at 20 to 30 instead of 0 hides most of that.
- Motors count as wind, and the hiss and flutter of wind above 800 Hz as everything else. Deep notes of music can count as wind as well.
- There is no level for music in the recording. The network has one, but it also finds "music" in humming motors, ziplines and water, and hardly any clip here has any.
- Singing counts as voices, as far as the network takes it for that. Not tried.
- It takes about as long as the sound, once. `INSTANT_SOUND_DEVICE=GPU` has the graphics chip do it, where OpenVINO reaches one.

## Licences

TUSS, code and weights: AGPL-3.0, Mitsubishi Electric Research Laboratories ([paper](https://arxiv.org/abs/2410.23987)). It is fetched from its makers at a fixed version, checked by SHA-256 and not part of this project. The test material (EARS, CC BY-NC 4.0; songs by Kevin MacLeod, CC BY 4.0) is not part of it either.
