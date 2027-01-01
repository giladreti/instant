# Tools

Nobody needs these to use `instant`, but for the files to double-click on Windows and the networks that find people and clean the sound.

| | |
|---|---|
| `run_tests.py` | runs the tests that a change can touch; `--all`: everything |
| `slot.sh` | lets two heavy jobs run at a time, the others wait |
| `times.py` | where the time of an export goes, step by step |
| **`windows/`** | |
| `Check this computer`, `Start instant`, `Set up finding people`, `Set up cleaning the sound` | to double-click, see [installing](../docs/install.md); `prepare.cmd` fetches what they need |
| `ready.py` | makes the C calculations with zig; `uv sync` calls it on Windows |
| `same_numbers.py` | whether two builds of the C calculations give the same numbers |
| **`track/`** | |
| `models.py` | fetches the networks that [find and follow](../docs/tracking.md) people, once |
| `compare.py` | judges detectors on clips of one's own |
| **`sound/`** | |
| `model.py` | fetches the network that finds [voices in the sound](../docs/own/sound.md), once |
| **`colours/`** | |
| `colour_report.py` | what a change does to the colours, [before and after on one page](../docs/colour-report.md) |
| **`sdk/`** | to compare with one's own copy of Insta360's MediaSDK, which is not here |
| `sdk.sh`, `video.sh` | run it on a clip, for single frames or a whole export, and keep what it draws |
| `glcap.c`, `show.py` | record its OpenGL calls, and sum them up |
| `cmp.py`, `nals.py` | compare frames, or the video in two files |
| `contrast.py`, `fringe.py` | its local contrast and defringe on a picture of ours |
| `gdb/` | what it has in memory at a step |
| `accessory/` | how it recognises lens guards and dive cases, and copies of clips to try that |
| `ida/` | asks a running IDA for a function |
