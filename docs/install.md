# Installing instant

For Windows first, and for people who do not write programs. [Linux](#linux) is below.

## Windows 10 or 11

You need an ordinary PC with an Intel or AMD processor and 10 GB or more of free disk: the program takes about 1 GB, twice that with everything below, and films and previews want room. You do not need an administrator's password.

1. **Get it.** On [the project's page](https://github.com/giladreti/instant) choose *Code*, then *Download ZIP* (about 80 MB, most of it the film). Right-click the file, choose *Extract All*, and pick a place where it can stay, such as your Documents folder.
   Do not start anything from inside the zip: it would not find its other files. The files to double-click are in the folder `tools\windows`.
   If somebody gave you `instant-windows.zip` instead, unpack that; there they are right in the folder `instant`.
2. **Check your computer.** Double-click **Check this computer**, not with *Run as administrator*: Windows then hides the driver for the processor from instant. The first time it fetches what it needs from the internet, about 290 MB, and makes its quick calculations for Windows, which takes some minutes.
   Then it says line by line what works. At the end it stitches a small made-up clip, as proof.
   - The last line should be `instant works on this computer.`
   - If the graphics chip has no driver, it names the maker's page. Get the newest driver there, start the computer again, and repeat this step.
   - If it offers to fetch a driver for the processor (120 MB) and you have no graphics chip that works, answer `Y`. The films are the same to the eye, but slow: about four seconds for each picture of a 360 video on the computer it was tested on, so two minutes for a second of film.
     In the editor, then choose a smaller size at *paused: full size*.
   - The whole text is also in the file `what instant found.txt`, in the main folder (`instant-main`, or `instant` from the small zip). If something fails, send that file to whoever gave you instant.
3. **Copy your clips** from the camera to a folder on the computer, `.insv` and `.lrv` files together. instant only reads them; it never changes them.
4. **Start.** Double-click **Start instant** and choose the folder with your clips. That window shows only folders, so your folder may look empty. Your browser opens with a picture of each clip. Click one to edit it.
   Finished films go to the folder `instant` in your Videos.
5. **End.** Close the black window that opened with it.

At the first double-click Windows asks whether to open the file, as *the publisher could not be verified*. If you trust the person who gave you the zip, take the tick from *Always ask before opening this file* and click *Run*.
Should a blue window say *Windows protected your PC* instead, click *More info*, then *Run anyway*. If no window comes, look for it in the task bar.

If the sharp picture in the editor does not come and it says *Failed to fetch*, look at the free disk: the browser keeps such pictures there.

**To remove it,** delete its folder and the folder `.cache\instant` in your user folder. Python and uv, which it fetched, are in `.local` and `AppData\Local\uv` in your user folder, if no other program uses them.
**A newer version:** unpack the new zip to a new folder. Your projects are in the folder `instant\projects` in your Videos and stay.

### What is different on Windows

- The processor decodes the clips and writes the films. The graphics chip does the stitching, the views and the colours. So it is slower than on Linux with Intel graphics.
- Finding and following people is not set up at first. Double-click **Set up finding people**, beside the other two. It fetches about 1 GB and works for some ten minutes, once. It needs 5 GB of free disk. What stays in use is about 700 MB; the rest is uv's store of downloads, which the command `uv cache clean` empties if you want the room back. Without all this, everything else works.
  It leaves out the network that tells shadows from people in low sun, which is another 1.5 GB to fetch: `uv run --no-project --script tools\track\models.py words`.
- Nothing from Insta360's MediaSDK works there, see below.

### In a terminal, from the source

With [uv](https://docs.astral.sh/uv/getting-started/installation/), and git if you like:

```powershell
git clone https://github.com/giladreti/instant
cd instant
uv sync
uv run instant doctor
uv run instant web $HOME\Videos --out $HOME\Videos\instant
```

No compiler is needed: `uv sync` fetches one (zig), makes the C calculations for your processor and does so again when a newer version brings other ones. If that fails, instant says so and works without them, slower.
Without a driver for a graphics chip, `uv sync --extra processor` fetches the one for the processor. `uv run --no-project --with ziglang tools/windows/package.py` makes the small zip for others, with the calculations for all kinds of processors in it.

## Linux

Needed: [uv](https://docs.astral.sh/uv/getting-started/installation/), an OpenCL driver for the graphics chip, an ffmpeg with `program_opencl`, libx264 and libx265, and better with gcc.

```bash
uv sync
uv run instant doctor                                   # what works, what is missing, and the command that repairs it
uv run instant web ~/Videos --out ~/Videos/exports
```

`instant doctor` installs nothing. It prints the command for Ubuntu, Fedora or Arch. Without gcc and ffmpeg's headers everything still works, slower.

## More than one graphics chip

instant takes the one with its own memory first. If `instant doctor` finds that another is quicker or that the first draws wrong pictures, it remembers the better one. `INSTANT_DEVICE=part of its name` chooses by hand.

## What needs Insta360's MediaSDK

instant does not contain the SDK, nor its networks, and they are not in the zip. Everything else works without them. These options need your own copy, on Linux:

| Option | Without the SDK |
|---|---|
| `--sdk-colorplus`, `--sdk-defringe`, `--sdk-deflicker`, `--stitch sdk-ai` | one line says that they need it; instant has its own defringe and deflicker |
| denoise for photos from ISO 400 on | the photo is stitched without it |
| recognising a dive case | say it yourself, with `--accessory` |

## What it was tested on

- **Linux:** one laptop, Ubuntu 24.04's relative Pop!_OS, Intel i7-1165G7 with Iris Xe graphics.
- **Windows:** Windows 10 22H2 in a virtual machine on that laptop, **without a graphics chip**, so the processor drew. An ordinary user, fresh system: the three files to double-click, the editor with preview, playing, saving and rendering, a made-up clip and photo, one frame of a real X4 clip, and finding people in it (the same eight as on Linux).
- **Not tested:** Windows 11, long clips, clips of other cameras than the X4 on Windows, any graphics chip under Windows, and any chip by AMD or NVIDIA. That is what *Check this computer* is for: it measures the made-up picture and says if it comes out wrong.

The same clip on another device is not the same to the last bit. The processor against the Intel chip on Linux, in values from 0 to 255:

| | the same | most apart |
|---|---|---|
| made-up clip, `--plain`, processor on Linux | 99.7 % | 1 |
| real X4 clip, `--plain`, processor on Windows | 98.8 % | 15, at a few points of the seam |
| real X4 clip, as usual, processor on Windows | 87.9 % | 26; on average 0.2 |

## Licences of the parts

instant fetches its parts from their makers; the zip holds only instant itself. If you pass parts on to others, their licences apply: ffmpeg with x264 and x265 is under the GPL, the network that finds people
(YOLOE, Ultralytics) under the AGPL-3.0, the one that follows them (SAM 2.1, Meta) under Apache-2.0, and Apple's MobileCLIP2, which is used once while the networks are set up, under Apple's own terms. Intel's driver for the processor has a licence of its own.
