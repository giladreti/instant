#!/usr/bin/env python3
"""Run the tests that a change can touch.
    tools/run_tests.py            what differs from main, committed or not
    tools/run_tests.py --all      everything: once before a batch goes into main
    tools/run_tests.py --list     only say which
A file that no rule names counts as touching everything. Two groups run at a time (tools/slot.sh)."""
import argparse, fnmatch, os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRAMES, FLOW, OTHER = (f"end_to_end -k test_{k}" for k in ("frames", "flow", "other"))
SEAM = [FLOW, OTHER, "accessory", "photo", "agree", "autostitch", "known_answer", "full_size", "whole_export"]
NONE = []
# the first rule that fits counts; names without src/instant/
RULES = [("tests/test_*.py", None), *((f, ["ready"]) for f in (".gitattributes", "hatch_build.py", "tools/windows/*")), ("native.py", ["native", "doctor", "ready"]), *((f, ["shared_pictures", FRAMES, FLOW, OTHER, "deflicker", "photo", "sdk_filters"]) for f in ("tests/conftest.py", "tests/kept_networks.py")), ("*.md", NONE), ("docs/*", NONE), (".gitignore", NONE), ("film/*", NONE), ("tools/sdk/accessory/*", ["guess"]), *((f"tools/sdk/{f}.py", ["sdk_filters"]) for f in ("fringe", "contrast")), ("tools/sdk/*", NONE), ("tools/colours/*", ["colour_report"]), ("tools/run_tests.py", ["run_tests"]), ("tools/*", ["small_tools"]),
         ("page/*", ["web", "page_look", "sound_tab", "live_sound"]), ("music.py", ["music", "sound_tab"]), ("web.py", ["web", "project", "sound_tab", "live_sound"]), ("draft.py", ["web"]), *((f, ["command_line", "defaults", "small_tools", "project", "music", "web", "export", "agree"]) for f in ("cli.py", "options.py", "names.py", "start.py")),
         *((f, ["command_line"]) for f in ("helping.py", "terminal.py")),
         ("project.py", ["project", "music", "web", "sound_tab", "chip"]), ("looks.py", ["looks", "web", "chip"]), ("kernels/looks.cl", ["looks"]), ("*enhance*", ["enhance", "looks", "rules", "chip"]), ("kernels/mean.cl", ["chip"]), ("picture.py", ["picture", "chip", "web", "photo", "small_tools"]), ("gyro.c", ["native", "gyro", "lock"]),
         ("adjust.py", ["adjust", "rules", "denoise", "web"]), ("kernels/adjust.cl", ["adjust", "denoise"]), ("defringe.py", ["own_defringe", "lens_colour", "defaults", "photo"]), ("kernels/defringe.cl", ["own_defringe"]),
         ("kernels/lateral.cl", ["own_defringe", "lens_colour"]), ("fog.py", ["fog"]), ("lampflicker.py", ["lampflicker", "chip"]), ("soundclean.py", ["soundclean", "sound_tab", "live_sound", "doctor"]), ("tools/sound/*", ["soundclean"]), ("tests/command_line.json", ["command_line"]), ("*deflicker.py", ["deflicker"]),
         ("autostitch.py", ["autostitch", "known_answer"]), ("parallax.py", ["parallax"]), ("dynamic.py", [OTHER, "accessory", "full_size", "guess"]), ("fusion.py", [OTHER, "accessory", "full_size"]),
         ("aistitch.py", [OTHER, "accessory", "photo", "full_size"]), ("optflow.py", [*SEAM, "parallax"]), ("fdsflow.py", SEAM), ("refine.py", ["photo", "accessory"]),
         ("block*.py", ["denoise", "full_size", "whole_export"]), ("denoise.py", ["denoise", "sdk_filters"]), ("photodenoise.py", ["photo"]), ("photo.py", ["photo"]), ("jpeg.py", ["photo"]),
         ("coolingshell.py", ["coolingshell", "accessory", "guess"]), ("accessory.py", ["accessory", "guess", "defaults", "photo"]), ("guess.py", ["guess", "defaults", "web"]), ("keeper.py", ["keeper", "web", OTHER]),
         ("sdknet.py", ["sdknet", "keeper", "colorplus", "sdkdefringe", "deflicker", OTHER]), ("colorplus.py", ["colorplus", "sdk_filters"]), ("sdkdefringe.py", ["sdkdefringe", "sdk_filters"]),
         ("chip.py", ["chip", "export", "watch", "web", "whole_export"]), ("export.py", ["chip", "export", "gpu_encoder", "project", "music", "whole_export"]), ("view.py", ["view", "project", "web"]), ("kernels/view.cl", ["view", "looks"]),
         ("watch.py", ["watch", "decode", "export"]), ("system.py", ["watch", "chip", "web", "project", "music", "export", "system"]), ("doctor.py", ["doctor"]), ("choose.py", ["command_line"]), ("level.c", ["native"]), ("synthetic.py", ["known_answer", "doctor", "system"]), ("probe.py", ["system", "web", "player", "small_tools", "decode"]), ("native.py", ["native", "chip", "decode", "gpu_encoder", "denoise", *SEAM]), ("decode*.*", ["chip", "decode", "whole_export"]), ("kernels/decoded.cl", ["chip", "decode"]), ("encode.c", ["chip", "gpu_encoder", "whole_export"]),
         ("search.c", ["native", "chip", "denoise", "full_size"]), ("seam.c", ["native", *SEAM]), ("kernels/own.cl", ["own_kernels", "chip", "denoise", "view", "full_size", "whole_export"]), ("kernels/pack.cl", ["own_kernels", "chip", "denoise", "full_size", "whole_export"]), ("kernels/defringe_pack.cl", ["own_kernels", "own_defringe", "chip", "whole_export"]), ("kernels/encoded.cl", ["gpu_encoder", "decode"]),
         ("maps.c", ["native", "alpha", "gyro", "lock", "chip", "full_size", "whole_export"]), ("kernels/defringe_own.cl", ["own_defringe", "lens_colour", "chip"]), ("player.py", ["player"]), ("sheet.py", ["small_tools"]), ("suggest.py", ["small_tools"]), ("redate.py", ["redate"]),
         *((f"{n}.py", ["track", "web"]) for n in ("track", "finder", "finding", "objects", "sphere", "steer", "between"))]


def changed():
    git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")
    return sorted({f for f in git("diff", "--name-only", git("merge-base", "main", "HEAD")[0]) + git("ls-files", "--others", "--exclude-standard") if f})


def every():
    return [n for p in sorted(ROOT.glob("tests/test_*.py")) for n in ([FRAMES, FLOW, OTHER] if p.stem == "test_end_to_end" else [p.stem[5:]])]


def tests(files):
    """The groups for these files, and the files that no rule names"""
    out, unknown, there = set(), [], every()
    for f in files:
        name = f.removeprefix("src/instant/")
        for pattern, groups in RULES:
            if fnmatch.fnmatch(name, pattern):
                n = f.removeprefix("tests/test_").removesuffix(".py")
                out.update([g for g in there if g.split()[0] == n] if groups is None else groups)
                break
        else:
            unknown.append(f)
    return there if unknown else [g for g in there if g in out], unknown


def main():
    q = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    q.add_argument("--all", action="store_true"), q.add_argument("--list", action="store_true"), q.add_argument("--python", default=sys.executable)
    a = q.parse_args()
    groups, unknown = (every(), []) if a.all else tests(changed())
    if unknown:
        print("everything, because of", *unknown)
    print(*groups or ["nothing to test"], sep="\n", flush=True)
    if a.list or not groups:
        return 0

    def run(g):
        n, *more = g.split()
        t = time.time()
        r = subprocess.run([ROOT / "tools/slot.sh", a.python, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=short", f"tests/test_{n}.py", *more], cwd=ROOT,
                           env={**os.environ, "PYTHONPATH": str(ROOT / "src")}, capture_output=True, text=True)
        print(f"{'ok    ' if not r.returncode else 'FAILED'} {time.time() - t:5.0f} s  {g}: {(r.stdout.strip().splitlines() or ['no output'])[-1]}", flush=True)
        return (g, r.stdout[-6000:] + r.stderr[-1000:]) if r.returncode else None
    with ThreadPoolExecutor(2) as pool:
        bad = [b for b in pool.map(run, groups) if b]
    for g, text in bad:
        print(f"\n==== {g}\n{text}")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
