"""What `--help`, `instant help` and Tab show. Like options.py it has to start quickly"""
import argparse
import copy
import os
import shlex
import shutil
import sys
from pathlib import Path

from rich_argparse import RawDescriptionRichHelpFormatter

FISH = """# Tab for instant, also as `uv run instant`; made by `instant completion fish`
function __instant_tab
    set -l line (commandline -cp | string replace -r '^.*?\\b(instant|insv)(?=\\s)' instant)
    set -lx COMP_LINE $line
    set -lx COMP_POINT (string length -- "$line")
    set -lx _ARGCOMPLETE 1
    set -lx _ARGCOMPLETE_SHELL fish
    set -lx _ARGCOMPLETE_IFS \\n
    set -lx _ARGCOMPLETE_DFS \\t
    set -lx _ARGCOMPLETE_SUPPRESS_SPACE 1
    PROGRAM 8>&1 9>/dev/null >/dev/null 2>&1
end
function __instant_by_uv
    set -l words (commandline -opc)
    test "$words[2]" = run; and contains -- instant $words
end
complete -c instant -c insv -f -k -a '(__instant_tab)'
complete -c uv -n __instant_by_uv -f -k -a '(__instant_tab)'"""
KEEP = {"fish": "uv run instant completion fish > ~/.config/fish/conf.d/instant.fish", "bash": "echo 'source <(instant completion bash)' >> ~/.bashrc",
        "zsh": "echo 'source <(instant completion zsh)' >> ~/.zshrc      # below compinit"}


class Formatter(RawDescriptionRichHelpFormatter):
    whole = False                                     # all of the help texts, not only their first lines
    group_name_formatter = staticmethod(lambda name: name if name.startswith("instant") else name[:1].upper() + name[1:])
    help_markup = text_markup = False
    styles = {**RawDescriptionRichHelpFormatter.styles, "argparse.groups": "bold", "argparse.args": "cyan", "argparse.metavar": "green", "argparse.prog": "bold"}      # these follow the terminal's theme, light or dark

    def __init__(self, prog, **how):
        super().__init__(prog, max_help_position=30, width=min(shutil.get_terminal_size().columns, 110) - 2)

    def add_argument(self, action):
        if action.help and action.help != argparse.SUPPRESS:
            action = copy.copy(action)
            first, *more = action.help.split("\n")
            action.help = ". ".join([first, *more]) if self.whole else first
        super().add_argument(action)


def names(p, command):
    """{option without dashes: its help} of a command, for Tab"""
    q = p.commands.get(command)
    return {(a.option_strings[1] if len(a.option_strings[0]) == 2 else a.option_strings[0]).lstrip("-"): a.help for a in q._actions if a.option_strings and a.help != argparse.SUPPRESS} if q else {}


def explain(p, command=None, option=None):
    """All of the help texts: of a command, or of one option"""
    q = p.commands.get(command) if command else p
    if q is None:
        p.error(f"argument COMMAND: invalid choice: {command!r} (choose from {', '.join(p.commands)})")
    found = [a for a in q._actions if a.help != argparse.SUPPRESS and option in (a.dest, a.metavar, *(s.lstrip("-") for s in a.option_strings))]
    if option and not found:
        q.error(f"argument OPTION: invalid choice: {option!r} (choose from {', '.join(names(p, command))})")
    Formatter.whole = True
    try:
        if not option:
            return q.print_help()
        f = q._get_formatter()
        f.start_section(q.prog)
        f.add_arguments(found)
        f.end_section()
        print(f.format_help(), end="")
    finally:
        Formatter.whole = False


def completion(shell=None):
    """Prints the shell's side of it"""
    shell = shell or Path(os.environ.get("SHELL", "")).name
    if shell not in KEEP:
        raise ValueError(f"say which shell: {', '.join(KEEP)}")
    if shell == "fish":
        program = Path(sys.executable).with_name("instant")                 # found without PATH, as after `uv run`
        print(FISH.replace("PROGRAM", shlex.quote(str(program)) if program.exists() else "instant"))
    else:
        import argcomplete
        print(argcomplete.shellcode(["instant", "insv"], shell=shell))
    if sys.stdout.isatty():
        print(f"\n# To have it in every new {shell}:\n#   {KEEP[shell]}")


def complete(p):
    """Answers the shell, which asks through the environment, and ends the program"""
    import argcomplete

    class Finder(argcomplete.CompletionFinder):
        def collect_completions(self, parsers, parsed, prefix):
            found = super().collect_completions(parsers, parsed, prefix)
            if not found and not prefix:                   # no command, file or value is missing: only options are left
                self.always_complete_options = "long"
                found = super().collect_completions(parsers, parsed, prefix)
            return found
    for q in (p, *p.commands.values()):
        for a in q._actions:
            if a.help and a.help != argparse.SUPPRESS:
                a.help = a.help.split("\n")[0].replace("%(choices)s", ", ".join(a.choices or ()))
            if a.choices and not isinstance(a, argparse._SubParsersAction):
                a.completer = lambda choices=a.choices, **_: choices
    Finder()(p, always_complete_options=False, default_completer=lambda **_: ())
