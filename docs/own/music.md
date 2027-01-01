# Music under a film (our own)

    instant video clip.insv out.mp4 --music song.mp3 --music-level 60 --sound-level 30 --music-duck 70

`music`. Used only when a project or the command line asks for it; else the sound is the SDK's, sample for sample. [Projects](../projects.md#music) has all the names.
The SDK can mix music, too, but its command line tool has no option for that, so we have nothing to compare with.

## The mix

1. The shots' own sound is put together as always: cut, sped up, faded, and now with the level of each shot.
2. The song is decoded to 48 kHz stereo, and every sample has its place in the film. What a file says of its length is often a guess, so a song is decoded once to count.
   Where a song is cut into, or cut off, it goes up and down within 5 ms, so that there is no click.
3. Both are added, and a limiter goes over the sum. It looks 11 ms ahead, turns down before a sample gets above -1.5 dB and takes up to half a second to come back. Where nothing is too loud it changes no sample.
   The 1.5 dB are for the AAC encoder, which made peaks up to 1.2 dB higher in our trials.

## While people talk

The clip's own sound is looked at 47 times a second, as it was recorded, before cuts and speed. Somebody talks where the sound has a pitch between 75 and 400 Hz (the spectrum repeats itself, measured above 200 Hz), stands 8 dB above what is there
all the time in that part of the clip, and does so at least five times within a second. The music goes down within half a second around that, a little before the first word, and stays down through short breaks.

Tried on six clips from cameras and compared with their spectrograms, not by ear: nothing found in two of them, which have only wind and noise, and one or two stretches of 1 to 3 seconds in each of the other four, where the spectrogram shows
a changing pitch. Whether all of that is speech nobody has listened for yet. Steady hum is left out. A dog, a gull or a radio that comes and goes counts as a voice, and a whisper or somebody far away in loud wind is missed.

## On the web page

The browser sends the song that you choose, and the server keeps a copy in `projects/music`. The page names songs by number, and the server gives out only their samples, only of songs that were sent or that a project in that folder names already.
While a clip plays, the song runs beside it and is put right when it gets away from the picture: mostly within 20 ms, for a moment after a cut up to half a second. The render has no such gaps. The limiter is missing there. How the [parts of the clip's own sound](sound.md#while-the-editor-plays) are played is another matter.
