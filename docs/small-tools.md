# Small tools

Our own, none of them is in the SDK. They only read your clips.

## Contact sheet

```bash
uv run insv sheet clip.insv sheet.jpg                      # 8 moments down, 6 directions across
uv run insv sheet clip.insv sheet.jpg --rows 12 --columns 8 --start 60 --end 90 --up=-20
```

One picture of the whole clip. The seconds at the left and the yaws at the top are those of [project files](projects.md), so what you see there can be written into one. The picture is levelled like a render; `yaw 0` is
the middle of the stitched sphere. A photo gives one row.

It is drawn from the camera's small copy (`.lrv` beside the clip) with the quick stitch of the web page's draft, so do not judge sharpness or the seam by it. Without a small copy it takes the clip itself, and each
row is then the last key frame before its time; the label says the time that is really shown, and a frame is not shown twice.
