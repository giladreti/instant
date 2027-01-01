"""What a change does to the colours, as a page to look at; nothing passes or fails. See docs/colour-report.md.

    tools/colours/colour_report.py SCENES -o FOLDER --after="--enhance vivid"
    tools/colours/colour_report.py SCENES -o FOLDER --before-code HEAD~3 [--after-code REVISION]"""
import argparse
import base64
import contextlib
import hashlib
import html
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
KEEP = 200                                     # pictures kept from earlier runs
GREY = np.array([.2126, .7152, .0722], np.float32)
VIEW = "--view", "--yaw", "--pitch", "--roll", "--fov", "--distance", "--keys"


# The numbers. Pictures are RGB, 8 bits

def lab(a):
    return cv2.cvtColor(a.astype(np.float32) / 255, cv2.COLOR_RGB2LAB)


def blurred(a, s):
    return cv2.GaussianBlur(a.astype(np.float32), (0, 0), s)


def tiles(a, n=16):
    """(rows, columns, n * n)"""
    h, w = (v // n for v in a.shape)
    return a[:h * n, :w * n].reshape(h, n, w, n).swapaxes(1, 2).reshape(h, w, -1)


def flat(grey):
    """Which tiles of 16x16 have no detail once the noise is blurred away, and are neither black nor white"""
    t = tiles(blurred(grey, 3))
    return (t.std(-1) < 1.5) & (t.min(-1) > 10) & (t.max(-1) < 245)


def noise(grey, where):
    """Standard deviation in the median tile, from second differences, so that a slope does not count (Immerkaer 1996). None: too few tiles"""
    if where.mean() < .005:
        return None
    d = np.abs(cv2.filter2D(grey, -1, np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], np.float32)))
    return float(np.median(tiles(d).mean(-1)[where]) * np.sqrt(np.pi / 2) / 6)


def measure(before, after):
    """({name: (before, after)}, {what differs})"""
    greys = [a.astype(np.float32) @ GREY for a in (before, after)]
    labs = [lab(a) for a in (before, after)]
    calm = [lab(blurred(a, 2)) for a in (before, after)]
    where = flat(greys[0])
    neutral = (np.hypot(calm[0][..., 1], calm[0][..., 2]) < 6) & (calm[0][..., 0] > 15) & (calm[0][..., 0] < 95)
    out = {"brightness": [float(g.mean()) for g in greys],
           "contrast": [float(g.std()) for g in greys],
           "local contrast": [float(np.abs(blurred(g, 1.5) - blurred(g, 12)).mean()) for g in greys],
           "black": [float((a.max(-1) <= 2).mean() * 100) for a in (before, after)],
           "white": [float((a.min(-1) >= 253).mean() * 100) for a in (before, after)],
           "clipped": [float(((a == 0) | (a == 255)).any(-1).mean() * 100) for a in (before, after)],
           "saturation": [float(np.hypot(l[..., 1], l[..., 2]).mean()) for l in labs],
           "noise": [noise(g, where) for g in greys]}
    for name, i in ("green to magenta", 1), ("blue to yellow", 2):
        out[name] = [float(l[..., i][neutral].mean()) if neutral.mean() >= .005 else None for l in calm]
    apart = np.abs(before.astype(int) - after).max(-1)
    y, x = np.unravel_index(apart.argmax(), apart.shape)
    return out, {"mean": float(np.linalg.norm(labs[0] - labs[1], axis=-1).mean()), "most": int(apart.max()), "at": (int(x), int(y)), "changed": float((apart > 0).mean() * 100),
                 "neutral": float(neutral.mean() * 100), "flat": float(where.mean() * 100)}


# The pictures

def scenes(path):
    """[(name, clip, second, options)] from lines such as: people "~/clips/a.insv" 12.5 --yaw 30 --fov 70"""
    out = []
    for n, line in enumerate(Path(path).read_text().splitlines(), 1):
        try:
            words = shlex.split(line, comments=True)
            if not words:
                continue
            name, clip, second, *options = words
            second = float(second)
            if not 0 <= second < 1e6:
                raise ValueError
        except ValueError:
            raise ValueError(f"{path}, line {n}: a scene is NAME CLIP SECOND and options such as --yaw 30 --pitch -5 --fov 70") from None
        if name in (s[0] for s in out):
            raise ValueError(f"{path}, line {n}: there is a scene {name} already")
        clip = Path(path).parent / Path(clip).expanduser()
        if not clip.is_file():
            raise ValueError(f"{path}, line {n}: there is no file {clip}")
        if not any(o.split("=")[0] in VIEW for o in options):
            options = ["--view", "perspective", *options]
        out.append((name, clip, second, options))
    if not out:
        raise ValueError(f"{path} has no scenes")
    return out


def package(tree):
    """The program's folder below src; it was called insv until December 2026"""
    for name in "instant", "insv":
        if (tree / name / "render.py").exists():
            return tree / name
    raise ValueError(f"there is no instant in {tree}")


def stamp(tree):
    """Changes with what can change a picture"""
    h = hashlib.sha256()
    for f in sorted(f for f in package(tree).rglob("*") if f.suffix in (".py", ".cl")):
        h.update(f"{f.relative_to(tree)} {f.stat().st_size}\n".encode() + f.read_bytes())
    return h.hexdigest()


def checkout(revision, folder):
    """The code of a git revision, or the working tree's: (folder, how to call it). It stays there, as numba keeps what it compiled beside it: half a minute"""
    git = lambda *a: subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, check=True).stdout
    if revision is None:
        return ROOT / "src", "working tree, " + git("log", "-1", "--format=%h").decode().strip() + (" with changes" if git("status", "--porcelain", "src") else "")
    try:
        commit = git("rev-parse", "--verify", "--end-of-options", revision + "^{commit}").decode().strip()
    except subprocess.CalledProcessError:
        raise ValueError(f"git knows no revision {revision}") from None
    if not (folder / commit).exists():
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder) as d:
            subprocess.run(["tar", "-x", "-C", d], input=git("archive", commit, "src"), check=True)
            (Path(d) / "src").rename(folder / commit)
    return folder / commit, f"{revision}: " + git("log", "-1", "--format=%h %cs %s", commit).decode().strip()


def key(code, clip, second, options):
    """The name of a picture: the same only if nothing that makes it has changed"""
    about = lambda p: [str(p.resolve()), p.stat().st_size, p.stat().st_mtime_ns]
    files = [about(p) for o in options if len(o) < 4000 and (p := Path(o.split("=", 1)[-1])).is_file()]
    ffmpeg = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True, check=True).stdout.split("\n")[0]
    return hashlib.sha256(json.dumps([code, about(clip), second, options, files, ffmpeg, [os.environ.get(n) for n in ("INSTANT_SDK", "INSTANT_PARALLAX")]]).encode()).hexdigest()[:32]


def work():
    """Runs with one version's code: jobs come as JSON, a line goes back for each"""
    sys.path.pop(0)                            # tools/colours/
    tree, name, folder, jobs = json.load(sys.stdin)
    out = os.fdopen(os.dup(1), "w")
    os.dup2(2, 1)                              # what the program says must not get among the answers
    import importlib
    cli, render, gyro = (importlib.import_module(f"{name}.{m}") for m in ("cli", "render", "gyro"))
    if not Path(cli.__file__).is_relative_to(tree):
        sys.exit(f"{cli.__file__} is not the code that was asked for")
    if hasattr(gyro, "orientation"):           # of a whole clip: many seconds for a long one, and the same for all its pictures
        whole, known = gyro.orientation, {}

        def orientation(raw):
            data = raw.tobytes()
            if data not in known:
                known[data] = whole(raw)
                for a in known[data]:
                    a.flags.writeable = False
            return known[data]
        gyro.orientation = orientation
    for job, clip, second, options in jobs:
        began, error = time.time(), None
        with tempfile.TemporaryDirectory(dir=folder) as d:
            try:
                c = render.Clip.open(clip)
                cli.main(["frames", clip, d, *options, "--start", str(0 if c.photo else int(second * Fraction(c.rate) + Fraction(1, 1000))), "--count", "1"])
                [made] = Path(d).glob("*.png")
                made.rename(Path(folder) / f"{job}.png")
            except SystemExit as e:
                error = "instant does not know these options" if e.code == 2 else str(e.code)
            except Exception as e:
                error = f"{type(e).__name__}: {e}"
        print(json.dumps([job, error, time.time() - began]), file=out, flush=True)


def render(tree, jobs, folder, told):
    """Makes the pictures that are missing, all in one process: {key: error}"""
    code = package(tree)
    failed = {j[0]: "the program that renders stopped" for j in jobs}
    p = subprocess.Popen([sys.executable, __file__, "--work"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=os.environ | {"PYTHONPATH": str(tree)})
    try:
        with contextlib.suppress(BrokenPipeError), p.stdin:
            json.dump([str(tree), code.name, str(folder), jobs], p.stdin)
        for line in p.stdout:
            job, error, seconds = json.loads(line)
            failed.pop(job)
            if error:
                failed[job] = error
            told(job, error, seconds)
    finally:
        if p.poll() is None and sys.exc_info()[0]:
            p.terminate()
        p.wait()
    return failed


# The page

def load(path):
    a = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if a is None:
        raise ValueError(f"could not read {path}")
    return a[..., ::-1]


def picture(a, alt):
    """JPEG without fewer colour samples; the numbers come from the PNG"""
    ok, data = cv2.imencode(".jpg", a[..., ::-1], [cv2.IMWRITE_JPEG_QUALITY, 95, cv2.IMWRITE_JPEG_SAMPLING_FACTOR, cv2.IMWRITE_JPEG_SAMPLING_FACTOR_444])
    return f'<img alt="{html.escape(alt)}" width="{a.shape[1]}" height="{a.shape[0]}" draggable="false" src="data:image/jpeg;base64,{base64.b64encode(data).decode()}">'


ROWS = [("brightness", "Mean brightness", "0 to 255", 1), ("contrast", "Contrast", "standard deviation of the brightness", 1),
        ("local contrast", "Local contrast", "mean difference of two blurs, 1.5 and 12 pixels", 2), ("black", "Black, %", "all channels 0 to 2", 2), ("white", "White, %", "all channels 253 to 255", 2),
        ("clipped", "A channel at its end, %", "0 or 255, so colour is lost", 2), ("saturation", "Saturation", "mean chroma in Lab", 1),
        ("green to magenta", "Greys, green − to magenta +", "Lab a of what was nearly grey", 1), ("blue to yellow", "Greys, blue − to yellow +", "Lab b of what was nearly grey", 1),
        ("noise", "Noise in flat areas", "standard deviation, levels of 255", 2)]


def number(v, digits, sign=False):
    text = f"{v:{'+' if sign else ''}.{digits}f}"
    return re.sub(r"^[+-](0(\.0+)?)$", r"\1", text).replace("-", "−")


def change(numbers, name, digits, times=False):
    a, b = numbers[name]
    if a is None:
        return "–"
    return f"× {b / a:.2f}" if times and a > 0 else number(b - a, digits, True)


def table(numbers, apart):
    rows = ""
    for name, title, what, digits in ROWS:
        a, b = numbers[name]
        cells = ("–", "–", "too few such areas") if a is None else (number(a, digits), number(b, digits), change(numbers, name, digits))
        rows += f"<tr><th scope=row>{title} <small>{what}</small></th>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"
    x, y = apart["at"]
    more = f"Largest difference in one pixel: <b>{apart['most']}</b> of 255, {x} from the left and {y} from the top. Mean difference: <b>{apart['mean']:.2f}</b> ΔE. " \
           f"Pixels that changed: {apart['changed']:.1f} %. Nearly grey were {apart['neutral']:.1f} % of the picture, flat {apart['flat']:.1f} %."
    return f"<table><tr><th></th><th scope=col>Before</th><th scope=col>After</th><th scope=col>Change</th></tr>{rows}</table><p>{more}</p>"


def page(results, before, after):
    """results: (name, where it is from, picture before, picture after, or an error in place of both). before, after: how to call the versions"""
    made = [(n, about, a, b, *measure(a, b)) for n, about, a, b in results if not isinstance(a, str)]
    failed = [r for r in results if isinstance(r[2], str)]
    made.sort(key=lambda r: -r[5]["mean"])
    moved = [r for r in made if r[5]["most"]]
    same = [r for r in made if not r[5]["most"]]
    ident = {r[0]: f"s{i}" for i, r in enumerate(made)}
    link = lambda r, more="": f'<a href="#{ident[r[0]]}">{html.escape(r[0])}</a>{more}'
    top = "<p><b>Changed most:</b> " + ", ".join(link(r, f" ({r[5]['mean']:.1f} ΔE)") for r in moved[:3]) + ".</p>" if moved else ""
    top += "<p><b>Did not change at all:</b> " + (", ".join(map(link, same)) if same else "none") + ".</p>"
    if failed:
        top += "<p class=bad><b>Could not be compared:</b></p><ul>" + "".join(f"<li>{html.escape(n)}: {html.escape(e)}</li>" for n, _, e, _ in failed) + "</ul>"
    if moved:
        top += "<div class=wide><table><tr><th scope=col>Scene<th scope=col>Mean difference, ΔE<th scope=col>Largest, of 255<th scope=col>Brightness<th scope=col>Contrast<th scope=col>Local contrast<th scope=col>Black, points of %" \
               "<th scope=col>White, points of %<th scope=col>Saturation<th scope=col>Greys to magenta<th scope=col>Greys to yellow<th scope=col>Noise</tr>"
        for r in moved:
            n = r[4]
            cells = [f"{r[5]['mean']:.2f}", r[5]["most"], change(n, "brightness", 1), change(n, "contrast", 1, True), change(n, "local contrast", 1, True), change(n, "black", 2), change(n, "white", 2),
                     change(n, "saturation", 1, True), change(n, "green to magenta", 1), change(n, "blue to yellow", 1), change(n, "noise", 2, True)]
            top += f"<tr><th scope=row>{link(r)}</th>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"
        top += "</table></div>"
    parts = []
    for name, about, a, b, numbers, apart in made:
        head = f'<section id="{ident[name]}"><h2>{html.escape(name)}</h2><p class=about>{html.escape(about)}</p>'
        if not apart["most"]:
            parts.append(f'{head}<p>Every pixel is the same in both versions.</p><div class="same">{picture(a, name)}</div></section>')
            continue
        x, y = (100 * (v + .5) / s for v, s in zip(apart["at"], a.shape[1::-1]))
        ring = f'<i class=ring style="left:{x:.2f}%;top:{y:.2f}%"></i>'
        pane = lambda side, title, p: f'<figure class="{side}"><div class=pane><div class=sheet>{picture(p, name + ", " + title.lower())}{ring}</div></div><figcaption>{title}</figcaption></figure>'
        parts.append(f'{head}<div class=pair style="--shape:{a.shape[1]}/{a.shape[0]}">{pane("before", "Before", a)}{pane("after", "After", b)}'
                     f'<div class=line role=slider tabindex=0 aria-label="Line between before and after" aria-valuemin=0 aria-valuemax=100 aria-valuenow=50></div></div><div class=wide>{table(numbers, apart)}</div></section>')
    values = {"BEFORE": html.escape(before), "AFTER": html.escape(after), "TOP": top, "SCENES": "\n".join(parts), "DATE": time.strftime("%Y-%m-%d %H:%M")}
    return re.sub(r"\{\{(\w+)\}\}", lambda m: values[m[1]], Path(__file__).with_suffix(".html").read_text())


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0], epilog="docs/colour-report.md has more")
    p.add_argument("scenes", type=Path, help="a text file, see tools/colours/colour_scenes.example.txt")
    p.add_argument("-o", "--out", type=Path, required=True, metavar="FOLDER", help="for report.html and the pictures; keep it out of git")
    for when in "before", "after":
        p.add_argument(f"--{when}", default="", metavar="OPTIONS", help=f'of instant frames, with an equals sign: --{when}="--enhance vivid"')
        p.add_argument(f"--{when}-code", metavar="REVISION", help="of git; without it the working tree")
    a = p.parse_args()
    began = time.time()
    try:
        if (a.before.split(), a.before_code) == (a.after.split(), a.after_code):
            raise ValueError("before and after are the same: give --before, --after, --before-code or --after-code")
        todo = scenes(a.scenes)
        kept = a.out.resolve() / "pictures"
        kept.mkdir(parents=True, exist_ok=True)
        sides, trees = [], {}
        for options, revision in (a.before, a.before_code), (a.after, a.after_code):
            tree, called = checkout(revision, a.out.resolve() / "code")
            code = stamp(tree)
            jobs = [(key(code, clip, second, o := [*where, *shlex.split(options)]), str(clip), second, o) for _, clip, second, where in todo]
            sides.append(([j[0] for j in jobs], (options.strip() or "no options") + f" ({called})"))
            trees.setdefault(code, (tree, {}))[1].update({j[0]: j for j in jobs if not (kept / f"{j[0]}.png").exists()})
        total, n, failed = sum(len(jobs) for _, jobs in trees.values()), 0, {}
        names = {k: s[0] for keys, _ in sides for k, s in zip(keys, todo)}

        def told(job, error, seconds):
            nonlocal n
            n += 1
            print(f"{n}/{total} {names[job]}: {error or f'{seconds:.1f} s'}", file=sys.stderr, flush=True)
        for tree, jobs in trees.values():
            if jobs:
                failed |= render(tree, list(jobs.values()), kept, told)
        results = []
        for (name, clip, second, where), x, y in zip(todo, sides[0][0], sides[1][0]):
            about = f"{clip.name}, second {second:g}, {shlex.join(where)}"
            if error := "; ".join(f"{when}: {failed[k]}" for when, k in (("before", x), ("after", y)) if k in failed):
                results.append((name, about, error, None))
                continue
            for k in x, y:
                os.utime(kept / f"{k}.png")
            one, two = load(kept / f"{x}.png"), load(kept / f"{y}.png")
            results.append((name, about, one, two) if one.shape == two.shape else (name, about, "the two pictures have different sizes", None))
        out = a.out / "report.html"
        out.write_text(page(results, sides[0][1], sides[1][1]))
        for old in sorted((f for f in kept.glob("*.png") if re.fullmatch(r"[0-9a-f]{32}", f.stem)), key=lambda f: -f.stat().st_mtime)[max(KEEP, 2 * len(todo)):]:
            old.unlink()
    except (ValueError, OSError, subprocess.CalledProcessError) as e:
        sys.exit(f"colour_report: {e}")
    print(f"{out}: {len(todo)} scenes, {total} pictures rendered, {2 * len(todo) - total} not needed again, {time.time() - began:.0f} s")


if __name__ == "__main__":
    work() if sys.argv[1:] == ["--work"] else main()
