"""The command line: the same options as before December 2026's new help, completion, colours, and a start without heavy imports"""
import argparse
import json
import os
import pickle
import pty
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from instant import accessory, cli, names, objects, options, render, terminal, view

OLD = Path(__file__).with_name("command_line.json")        # what the parser was before; written by `python tests/test_command_line.py`, only on purpose
PARSED = """info a.insv|frames a.insv out|frames a.insv out --start 5 --count 3 --size 1024x512 --plain|photo a.insp a.jpg --stitch sdk-ai --sdk /s --definition 40|video a.insv o.mp4
video a.insv o.mp4 --count 9 --direction-lock --no-flowstate --accessory none --10bit --crf 20 --preset slow --sound copy --progress --codec hevc_vaapi --bitrate 60M
video a.insv o.mp4 --defringe 20 --no-defringe|video a.insv o.mp4 --no-defringe --defringe 20|video a.insv o.mp4 --no-denoise --fusion --no-sdk-deflicker --cooling-shell --no-fusion|video --exposure -20 --tint=-3 a.insv o.mp4
video a.insv o.mp4 --deflicker 50 --defog 30 --enhance vivid --enhance-strength 40 --look bw --look-strength 7|video a.insv o.mp4 --view fisheye --yaw -90 --pitch 1.5 --roll 2 --fov 60 --distance .5 --keys k.json
video a.insv o.mp4 --exp 5 --no-den --parallax-model f --sdk-colorplus --sdk-defringe|video a.insv o.mp4 --music s.mp3 --music-level 60 --sound-level 30 --music-fade 1,3 --music-at 2 --music-from 1.5 --music-duck 70 --music-repeat|edit a.insv -o p.json|check p.json|render p.json|render p.json -o out --join f.mp4 --shot a --shot b --size 640x480 --preview
find a.insv|find a.insv --at 2 --from 1 --to 3 --no-shapes --json -o x --picture p.png --width 100 --plain --direction-lock|track a.insv --at .3 --yaw -170 --pitch 20 -o k.json
track a.insv --at 1 --yaw 0 --pitch 0 -ok.json --box 10x20 --fill 50 --calm 2 --within 3 --track t --from 1 --to 2 --size 640x480 --accessory nd-filter --no-flowstate|sheet a.insv s.jpg|sheet a.insv s.jpg --rows 2 --columns 3 --up=-30 --start 1 --end 2
suggest a.insv -o p.json --shots 3 --length 4|player a.mp4|player a.mp4 -o b.html --play|date a.insv b.insp|date a.insv --set=-1d12h --write|date a.insv --undo|web|web dir --out o --port 0 --sdk /s --parallax-model f""".replace("\n", "|").split("|")
REFUSED = """|vidoe|info|frames a.insv|video a.insv o.mp4 --size 5x5|video a.insv o.mp4 --size 1025x512|video a.insv o.mp4 --defringe 101|video a.insv o.mp4 --music s.mp3 --music-fade 1,2,3|video a.insv o.mp4 --sound-level 101|video a.insv o.mp4 --stitch glue|video a.insv o.mp4 --sizze 2x2|video a.insv o.mp4 --de 3
track a.insv --at 1|track a.insv --at 1 --yaw 0 --pitch 0 -o k --box 0x5|sheet a.insv s.jpg --rows 61|sheet a.insv s.jpg --columns 2|date|date a.insv --set 2026 --undo|photo a.insp a.jpg --start 3|web --port x|track a.insv --at 1 --yaw 0 --pitch 0 -o k --calm -1""".replace("\n", "|").split("|")


def told(parser):
    """All of a parser but its words"""
    plain = lambda v: v if v is None or isinstance(v, (bool, int, float, str)) else [plain(x) for x in v] if isinstance(v, (tuple, list)) else str(v)
    return {"options": sorted(([a.option_strings, a.dest, type(a).__name__, plain(a.nargs), plain(a.const), plain(a.default), getattr(a.type, "__name__", None), None if a.choices is None else [*a.choices], a.required]
                               for a in parser._actions if a.option_strings), key=str),
            "arguments": [[a.dest, plain(a.nargs), plain(a.default), getattr(a.type, "__name__", None), a.required] for a in parser._actions if not a.option_strings],
            "one of": [sorted(a.dest for a in g._group_actions) for g in parser._mutually_exclusive_groups]}


def read(words):
    return {k: str(v) if isinstance(v, Path) else v for k, v in json.loads(json.dumps(vars(cli.parser().parse_args(words.split())), default=lambda v: str(v))).items() if k != "run"}


def commands():
    return next(a for a in cli.parser()._actions if isinstance(a, argparse._SubParsersAction)).choices


def now():
    return {"commands": {k: told(q) for k, q in commands().items()}, "parsed": {w: read(w) for w in PARSED}}


def test_every_option_is_as_it_was():
    old, new = json.loads(OLD.read_text()), json.loads(json.dumps(now()))
    for w, a in old["parsed"].items(): assert new["parsed"][w] == a, w
    for k, a in old["commands"].items(): assert new["commands"][k] == a, k
    assert {*new["commands"]} - {*old["commands"]} == {"help", "completion", "doctor"}


@pytest.mark.parametrize("words", REFUSED)
def test_mistakes_end_with_code_2(words, capsys):
    with pytest.raises(SystemExit) as e: cli.main(words.split())
    out = capsys.readouterr(); assert e.value.code == 2 and not out.out and out.err.startswith("usage: instant") and ": error: " in out.err and "\x1b" not in out.err


@pytest.mark.parametrize("words,meant", [("vidoe a b", "video"), ("video a b --sizze 2x2", "--size"), ("video a b --stitch optflo", "optflow"), ("video a b --qqqq", None), ("help video stich", "stitch"), ("help vidoe", "video")])
def test_did_you_mean(words, meant, capsys):
    with pytest.raises(SystemExit): cli.main(words.split())
    err = capsys.readouterr().err; assert err.endswith(f"; did you mean {meant}?\n") if meant else "did you mean" not in err


def test_options_can_go_to_another_process():
    for w in PARSED: a = cli.parser().parse_args(w.split()); assert vars(pickle.loads(pickle.dumps(a))).keys() == vars(a).keys()


def test_names_are_those_of_the_code():
    assert names.STITCH == tuple(render.STITCH) and names.ACCESSORIES == tuple(accessory.TYPES) and names.VIEWS == tuple(view.MODES) and objects.SUFFIX in cli.parser().commands["find"].format_help()


def test_every_option_has_help_and_a_group():
    p = cli.parser(); assert sorted(n for g in options.COMMANDS.values() for n in g) == sorted(p.commands)
    for k, q in p.commands.items():
        assert all(a.help for a in q._actions), k
        text = q.format_help(); assert max(map(len, text.split("\n"))) <= 110 and f"instant {k}" in text.split("Examples:")[1]


def test_help_says_more(capsys):
    cli.main(["help", "video", "--stitch"]); more = capsys.readouterr().out; assert "9 cm" in more and "--codec" not in more
    cli.main(["help", "video"]); assert "9 cm" in capsys.readouterr().out.replace("\n", " "); assert "9 cm" not in cli.parser().video.format_help()


# ---- the program on its own

SRC = Path(__file__).resolve().parent.parent / "src"
ENV = {k: v for k, v in os.environ.items() if k not in ("NO_COLOR", "FORCE_COLOR", "COLUMNS")} | {"PYTHONPATH": str(SRC), "TERM": "xterm-256color"}


def on_a_terminal(words, **env):
    """What it writes to one"""
    ours, its = pty.openpty()
    p = subprocess.Popen([sys.executable, "-m", "instant", *words], stdin=its, stdout=its, stderr=its, env=ENV | env); os.close(its)
    out = b""
    while True:
        try: got = os.read(ours, 4096)
        except OSError: break
        if not got: break
        out += got
    os.close(ours); p.wait(); return out.decode()


@pytest.mark.parametrize("words", [["--help"], ["video", "--help"], ["completion", "fish"], ["nonsense"]])
def test_starts_without_the_heavy_ones(words):
    say = f"import sys; sys.argv[1:] = {words}\ntry: from instant.start import run; run()\nexcept SystemExit: pass\nprint([m for m in ('numpy', 'cv2', 'numba', 'av', 'instant.cli') if m in sys.modules])"
    p = subprocess.run([sys.executable, "-c", say], env=ENV, capture_output=True, text=True); assert p.stdout.split("\n")[-2] == "[]", p


COLOUR = re.compile(r"\x1b\[[\d;]*[34]\dm")             # the colours that are used, not bold and not the terminal's own


@pytest.mark.parametrize("words", [["video", "--help"], ["vidoe"], ["info", "none.insv"]])
def test_colours_only_on_a_terminal(words):
    p = subprocess.run([sys.executable, "-m", "instant", *words], env=ENV, capture_output=True, text=True); assert "\x1b" not in p.stdout + p.stderr and (p.stdout or p.stderr)
    assert COLOUR.search(on_a_terminal(words).replace("\x1b[39m", "")) and not COLOUR.search(on_a_terminal(words, NO_COLOR="1").replace("\x1b[39m", "")) and "\x1b" not in on_a_terminal(words, TERM="dumb")


def test_bar(monkeypatch, capsys):
    terminal.progress("x")(1, 2); assert capsys.readouterr() == ("", "")                       # nobody sees it
    say = "from instant import terminal as t\nb = t.progress('stitching', 'frames')\nb(0, 30); b(7, 30); t.note('hello'); b(30, 30); t.note('end')"
    ours, its = pty.openpty(); subprocess.run([sys.executable, "-c", say], stderr=its, env=ENV, check=True); os.close(its); text = os.read(ours, 99999).decode(); os.close(ours)
    assert "30/30" in text and "100%" in text and "frames/s" in text and "hello" in text and text.rstrip().endswith("end")


# ---- Tab

@pytest.fixture
def folder(tmp_path):
    for f in ("a.insv", "my clip.insv", "b.INSP", "notes.txt", "sub dir/q.insv", ".hidden/x"): (tmp_path / f).parent.mkdir(exist_ok=True); (tmp_path / f).write_text("")
    (tmp_path / "k.json").write_text('{"shots": [{"name": "kite"}, {"name": "the boat"}]}'); return tmp_path


OFFERED = [("instant vi", ["video"]), ("instant video ", ["a.insv", "my clip.insv", "sub dir/"]), ("instant photo ", ["b.INSP", "sub dir/"]), ("instant frames a.insv ", ["sub dir/"]), ("instant check ", ["k.json", "sub dir/"]),
           ("instant video a.insv o.mp4 --stitch ", [*names.STITCH]), ("instant video a.insv o.mp4 --def", ["--defringe", "--deflicker", "--defog", "--definition"]), ("instant video a.insv o.mp4 --count ", []),
           ("instant render k.json --shot ", ["kite", "the boat"]), ("instant help video sti", ["stitch"]), ("instant date a.insv --set 2026 --u", []), ("instant completion ", ["fish", "bash", "zsh"])]


@pytest.mark.parametrize("line,offered", OFFERED)
def test_words_offered(line, offered, folder):
    e = {"_ARGCOMPLETE": "1", "_ARGCOMPLETE_IFS": "\n", "_ARGCOMPLETE_SHELL": "fish", "_ARGCOMPLETE_SUPPRESS_SPACE": "1", "_ARGCOMPLETE_STDOUT_FILENAME": str(folder / ".out"), "COMP_LINE": line, "COMP_POINT": str(len(line))}
    subprocess.run([sys.executable, "-m", "instant"], env=ENV | e, cwd=folder, capture_output=True); assert sorted((folder / ".out").read_text().split("\n")) == sorted(offered or [""])


@pytest.fixture
def program(tmp_path_factory):
    """The command as an install makes it, but of this code: the installed one may be older"""
    f = tmp_path_factory.mktemp("bin") / "instant"; f.write_text(f"#!{sys.executable}\nfrom instant.start import run\nrun()\n"); f.chmod(0o755); return f


@pytest.mark.skipif(not shutil.which("fish"), reason="no fish")
def test_fish(folder, program):
    script = subprocess.run([sys.executable, "-m", "instant", "completion", "fish"], env=ENV, capture_output=True, text=True).stdout
    script, n = re.subn(r"^    \S*instant (?=8>&1)", f"    {program} ", script, flags=re.M); assert n == 1
    ask = lambda line: [x.split("\t") for x in subprocess.run(["fish", "--no-config", "-c", script + "\ncomplete -C $argv[1]", line], cwd=folder, env=ENV, capture_output=True, text=True).stdout.splitlines()]
    for line, offered in OFFERED: assert sorted(x[0] for x in ask(line)) == sorted(offered), line
    assert ask("uv run instant sh") == [["sheet", "the whole clip in one picture"]] == ask("echo a; instant sh") and ["my clip.insv"] in ask('instant video "my')


@pytest.mark.skipif(not shutil.which("bash"), reason="no bash")
def test_bash(folder, program):
    ask = lambda line, n: subprocess.run(["bash", "--norc", "-c", f"source <(instant completion bash); COMP_LINE='{line}' COMP_POINT={len(line)} COMP_TYPE=9 COMP_WORDS=({line}) COMP_CWORD={n}; _python_argcomplete instant; printf '%s\\n' \"${{COMPREPLY[@]}}\""],
                                         cwd=folder, env=ENV | {"PATH": f"{program.parent}:{os.environ['PATH']}"}, capture_output=True, text=True).stdout.split("\n")[:-1]
    assert [x.strip() for x in ask("instant vi", 1)] == ["video"] and ask("instant video ", 2) == ["a.insv", "my\\ clip.insv", "sub\\ dir/"]


if __name__ == "__main__":
    lines = lambda d: ",\n".join(f"{json.dumps(k)}: {json.dumps(v)}" for k, v in d.items())
    OLD.write_text("{" + ",\n\n".join(f'"{k}": {{\n{lines(v)}}}' for k, v in now().items()) + "}\n")
