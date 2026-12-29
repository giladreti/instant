"""Writes SCRIPT.md, the whole film in words, and captions.srt out of the source: page/film.js says when what is on screen, prep/ which clip it comes from and how it was made. Run it after every change; nothing is typed twice.
script.py --lengths prints the seconds of the scenes, for make.sh"""
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RATE = 30000 / 1001
text = (HERE / "page/film.js").read_text()
order = re.search(r"export const scenes = \[(.*?)\]", text)[1].replace(" ", "").split(",")
scenes = []
for name in order:
    m = re.search(rf"^const {name} = \{{ length: (\d+), title: (['\"])(.*?)\2, shows: (['\"])(.*?)\4,\n(.*?)^// --- ", text, re.S | re.M)
    scenes.append({"length": int(m[1]), "title": m[3], "shows": m[5].replace("\\'", "'"), "code": m[6]})
if "--lengths" in sys.argv:
    print(*(s["length"] for s in scenes))
    sys.exit()

# what each picture is made from: the lines of stitch.sh and footage.sh, and the clip at the head of the scripts
made = {}
for file in ("stitch.sh", "footage.sh"):
    for m in re.finditer(r"^r (\S+) (\d+) (\d+) (\d+) ?(.*)$", (HERE / "prep" / file).read_text(), re.M):
        name, clip, first, count, options = m.groups()
        first, count = int(first), int(count)
        options = re.sub(r"\$near", re.search(r'^near="(.*)"', (HERE / "prep/stitch.sh").read_text(), re.M)[1], options).replace("$PANO", "5760x2880").replace("$FLAT", "1920x1080")
        moving = file == "footage.sh"
        made.setdefault(("moving " if moving else "") + re.sub(r"\..*", "", name), []).append((clip, first, count if moving else 1, f"instant frames VID_*_{clip}.insv OUT --start {first}" + (f" --count {count}" if moving else "") + (" " + options if options else "")))
head = lambda file, name: re.search(rf"^(?:\w+, )*{name}\b.*?= *\(?\"(\d+)\"", (HERE / "prep" / file).read_text(), re.M)[1]
BY = {"lens_": ("lenses.py", "NUMBER"), "file": ("lenses.py", "NUMBER"), "map": ("lenses.py", "NUMBER"), "moving lens": ("lenses.py", "NUMBER"), "motion": ("motion.py", "NUMBER"), "shake": ("motion.py", "NUMBER"), "seam": ("seam.py", "NUMBER"), "noise": ("noise.py", "NUMBER"),
      "clean": ("noise.py", "NUMBER"), "finds": ("find.py", "NUMBER"), "crowd": ("follow.py", "CROWD"), "follow": ("follow.py", "WALK"), "cursor": ("editor.py", "NUMBER"), "moving editor": ("editor.py", "NUMBER")}


def clock(t, srt=False):
    return f"{int(t // 3600):02d}:{int(t // 60) % 60:02d}:{int(t) % 60:02d},{round(t % 1 * 1000):03d}" if srt else f"{int(t // 60)}:{t % 60:04.1f}"


def sources(code):
    seen, lines = set(), []
    names = ["moving " + n for n in re.findall(r"movie\('(\w+)/", code)] + re.findall(r"(?:jpg|json)\('(\w+)\.", code) + re.findall(r"'(hero_\w+)'", code) + (["hand_template", "hand_optflow", "hand_ai"] if "`hand_${k}.jpg`" in code else []) + (["shake"] if "`shake/" in code else [])
    for n in names:
        if n in seen:
            continue
        seen.add(n)
        for clip, first, count, command in made.get(n, []):
            lines.append((clip, f"clip {clip}, " + (f"{first / RATE:.1f} to {(first + count) / RATE:.1f} s" if count > 1 else f"at {first / RATE:.1f} s") + f": `{command}`"))
        if n not in made:
            file, what = next((v for k, v in BY.items() if n.startswith(k)), (None, None))
            assert file, f"nobody says where {n} comes from"
            if file not in seen:
                seen.add(file)
                lines.append((head(file, what), f"clip {head(file, what)}: `film/prep/{file}`"))
    return [l for _, l in sorted(lines)]


out, srt, at = [], [], 0
total = sum(s["length"] for s in scenes)
out.append(f"# The walkthrough film, in words\n\nMade by `film/script.py` from the source; do not edit. {total // 60}:{total % 60:02d} minutes. Times are minutes and seconds of the film; clips are the user's own X4 clips, by the number at the end of their names.\n")
for i, s in enumerate(scenes, 1):
    out.append(f"## {i}. {s['title']}: {clock(at)}, {s['length']} s\n\n{s['shows']}\n")
    said = [(float(a), float(b), w.replace("\\'", "'"), kind) for kind, w, a, b in re.findall(r"\b(caption)\('((?:[^'\\]|\\.)*)', u, ([\d.]+), ([\d.]+)", s["code"])]
    said += [(float(a), float(c), w, "typed") for w, a, b, c in re.findall(r"typed\('([^']*)', u, ([\d.]+), ([\d.]+), ([\d.]+)", s["code"])]
    for a, b, w, kind in sorted(said):
        out.append(f"- {clock(at + a)} to {clock(at + b)}: " + (f"typed `{w}`" if kind == "typed" else f"\"{w}\""))
        srt.append((at + a, at + b, w))
    out.append("\nFrom:\n\n" + "\n".join("- " + l for l in sources(s["code"])) + "\n")
    at += s["length"]
(HERE / "SCRIPT.md").write_text("\n".join(out))
srt.sort()
(HERE / "captions.srt").write_text("\n".join(f"{i}\n{clock(a, True)} --> {clock(min(b, srt[i][0] if i < len(srt) else b), True)}\n{w}\n" for i, (a, b, w) in enumerate(srt, 1)))
print(f"SCRIPT.md, captions.srt: {len(scenes)} scenes, {len(srt)} captions, {total} s")
