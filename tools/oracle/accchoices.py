"""The SDK's answers on copies with exchanged pictures, for tests: writes accchoices.txt from my runs' logs.
  accchoices.py LISTS-FOLDER LOGS-FOLDER > accchoices.txt        (lists: NAME|CLIP|EDITS|FRAMES, as accmeta.py and accframes.py take them)"""
import re, sys
from pathlib import Path
print("# clip | edits (accmeta.py) | pictures (accframes.py; none: the clip's own) | the SDK's choice with -camera_accessory_type -1")
for name in ("b1", "b2", "b3", "b4", "b10", "b11"):
    for l in (Path(sys.argv[1]) / name).read_text().splitlines():
        n, c, e, f = (l.split(":") + [""])[:4] if name in ("b1", "b2") else l.split("|")
        log = Path(sys.argv[2]) / f"acccheck_{'v' if name in ('b1', 'b2') else 'f'}_{n}/log"
        got = re.findall(r"finally choose accessory type: (\d+)", log.read_text(errors="replace")) if log.exists() else []
        if got and not re.search(r"\bm\d:", f): print(c[:-5], e, f, got[-1], sep=" | ")
