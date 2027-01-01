# The recording date

For a camera whose clock was wrong. **`instant date` is the only command that writes to camera files**, and only with `--write`. The web page does the same under the round i beside Help: it shows the change, and writes only after a click that confirms exactly that one, one clip at a time and not while a render uses the clip.

```bash
uv run instant date VID_*.insv                                # when they were recorded; changes nothing
uv run instant date VID_*.insv LRV_*.lrv --set 2026           # shows what would change; changes nothing
uv run instant date VID_*.insv LRV_*.lrv --set 2026 --write   # does it
uv run instant date VID_*.insv LRV_*.lrv --undo --write       # the old date again
```

`--set` takes a year (same day and time), a day (`2026-10-06`, same time), a day and time (`"2026-10-06 22:31:38"`) or a shift: `+3h`, and with an equals sign `--set=-1d12h`.

## What it changes

All times of a recording move by the same number of seconds, each in its place and with as many bytes as before:

| Where | What |
|---|---|
| the camera's notes at the end of the file | field 7, camera time as a number such as 20261006223138; fields 36, 98.3 and 98.4, milliseconds in UTC |
| the MP4 header | `mvhd`, and `tkhd` and `mdhd` of every track: created and modified, seconds since 1904 in UTC |
| a photo's EXIF | three dates as text |

A time more than two days away from the recording's is something else and stays. Not changed: pictures, sound, gyro data, the name, the name noted inside, **the file's own time**, and the card's list `fileinfo_list.list`. The small copy (`.lrv`) is a
file of its own: name it too, or `instant` reminds you.

As the file's time and size stay, a backup program that goes by those (such as `rsync` without `--checksum`) does not notice the change.

## How it stays safe

- All files are read and checked before the first one is written. A date that does not fit its place is an error; the MP4 header of these cameras ends in 2040.
- Old and new bytes are noted in `~/.local/state/instant/dates.jsonl` before the first one is written. `--undo` works from that list and knows a file by its bytes, so it may have been moved or renamed. Repeated, it goes further back.
- A file is written only where every place still has the bytes that were read.
- A checksum of all other bytes is taken before and after. If they differ, or writing fails, the old bytes are put back. A power cut in between leaves the list, with which the places can be repaired by hand.

## Checked

On copies of an X4 clip, an X5 clip and an X4 photo, set to 2019 and back: 18, 22 and 4 places changed; `cmp` found 76, 91 and 11 differing bytes; frames 30 and 31 of the X4 clip, frame 0 of the X5 clip and the photo render the same, byte for
byte; the files' times are the same; after `--undo` the SHA-256 is the original's. X4 Air files have the same places and X6 files all but fields 98.3 and 98.4; those were only read.
