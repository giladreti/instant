# Sound of a video export

Part of [what the SDK does](README.md), step 14c. In our code: `export.raw_sound` (steps 1 to 3 and the length), `export.encode_sound` (step 5).
The raw samples go from one to the other in blocks of 1024, 48 kHz stereo float; our own [music](../own/music.md) is mixed in between them, and our [levels for voices, wind and the rest](../own/sound.md) change what `raw_sound` reads.

## Steps

1. **Decode.** FFmpeg's `aac` decoder on the clip's first sound track, to float. Packets with a negative time (before an edit list's start) are not decoded.
2. **The clip's own filters** (`fcp::ClipAudioStream::InitStream`, 0x506c610), in this order. Those in brackets are made only when
   their setting is on; in the exports we ran none changed a sample.
   range of times, [beamforming], [wind noise removal], [voice enhancement], [ambisonics], [noise removal], resampling to 48 kHz stereo float
   (libswresample's default), [speed], resampling again, [fade in and out], volume.
   Out come frames of 1024 samples; an unfinished last one is dropped. Where the clip has no more sound, frames of zeros are made up
   to the end of the video ("create mute frame time" in the log). A clip without sound gets zeros throughout.
3. **Mixing** (`fcp::MixAudioStream`, `AudioMixRangeProcessor`, `AudioMixNode`). The time line is cut into ranges with the same inputs, each with an FFmpeg
   filter graph of its own (`AudioMixNode::GenFilterDesc`, 0x5041b60):
   `amix=inputs=N:dropout_transition=..:duration=..:normalize=0:weights=..,alimiter=limit=..:attack=..:release=..`, where the parts not set are left out.
   With the clip alone it is `amix=inputs=1:duration=shortest:weights=1`, which changes nothing.
4. **Music and effects** are inputs of that mixer. `fcp::BgmAudioStream::InitStream` (0x5065180) prepares each one: resampling to the same format, then,
   if set, fade, volume and ducking (`AudioDuckFilter`). So everything is mixed as 48 kHz stereo float, after the clip's own
   filters and before the encoder. Read in the code only: the command line tool has no option for music, so we have not seen it run.
5. **Encode.** FFmpeg's own `aac` encoder, 128000 bit/s, 1024 samples a frame, all else default. Its first packet is the encoder's delay
   (1024 samples, time -1024), which the mp4's edit list skips, so sound and picture both start at 0.

The length follows from the number of video frames: `(int)(frames * step / (1024000 / 48000.0))` frames of 1024 samples, with `step = 1000 / fps`.
A longer sound track is cut there. The sound so ends up to 21.3 ms before the picture.

## The encoder's version matters

The SDK has FFmpeg 6.0 (Lavc60.3.100). Ubuntu's 6.1.1 gives a sound that differs by up to 0.23, though its arithmetic is the same:
the encoder writes its version string into every 256th packet, the first included, and those bits count in its rate control, whose `lambda`
carries over from packet to packet. "Lavc60.31.102" is one letter longer than "Lavc60.3.100". FFmpeg 6.1.1 built with the shorter
string gives the SDK's samples. So does FFmpeg 7.0.2 (Lavc61.3.100), which the Python package PyAV 13.1.0 carries; we use it for this step
only, and that is why its version is pinned.

Checked on five whole clips (X4, X4 Air, X5 at 29.97 and at 25 fps, X6): the decoded samples are equal, all of them.

## Not reproduced

- Sound with an edit list: the SDK does not decode the packet before its start, so the first samples differ a little.
- Sound that is not 48 kHz: the SDK drops the unfinished last frame, we keep it.

Neither occurs in a clip we have from a camera; we saw them on clips made for the purpose, which also had one and four channels.
Those two layouts go through FFmpeg's usual conversion to stereo.
