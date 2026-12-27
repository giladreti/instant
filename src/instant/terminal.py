"""What people see while the program works: notes, errors and a progress bar, in colour. Programs that read along get plain lines"""
import os
import sys

_bar = None                                    # the one that is on the screen


def shown():
    return sys.stderr.isatty() and os.environ.get("TERM") != "dumb"


def _console():
    from rich.console import Console
    return _bar.console if _bar else Console(stderr=True, highlight=False)


def _say(style, who, text):
    from rich.text import Text
    _console().print(Text.assemble((who, style), text), soft_wrap=True)


def note(text):
    if shown():
        _say("bold cyan", "instant: ", text)
    else:
        print(f"instant: {text}", file=sys.stderr)


def failed(text):
    """An error, as sys.exit would print it"""
    if shown() and text.startswith("instant: "):
        _say("bold red", "instant: ", text.removeprefix("instant: "))
    else:
        print(text, file=sys.stderr)


def wrong(usage, who, text, more):
    """A mistake in the command line"""
    if shown():
        print(usage, file=sys.stderr)
        _say("bold red", who, text)
        _say("cyan", more, "")
    else:
        print(f"{usage}\n{who}{text}", file=sys.stderr)


def progress(what, unit=None):
    """A function (done, total) that draws a bar, if somebody sees it. unit: of which it says how many a second"""
    if not sys.stderr.isatty():
        return lambda n, total: None
    if not shown():
        return lambda n, total: print(f"\r{what} {n}/{total}", end="" if n < total else "\n", file=sys.stderr, flush=True)

    def step(n, total):
        global _bar
        if not _bar:
            from rich import progress as r

            class Speed(r.ProgressColumn):
                def render(self, task):
                    speed = task.completed / task.elapsed if task.finished and task.elapsed else task.speed
                    return r.Text(f"{speed:.1f} {unit}/s" if speed else "")
            _bar = r.Progress(r.TextColumn("{task.description}"), r.BarColumn(complete_style="cyan", finished_style="green"), r.TaskProgressColumn(), r.MofNCompleteColumn(), *([Speed()] if unit else []), r.TimeRemainingColumn(elapsed_when_finished=True),
                              console=_console(), redirect_stdout=sys.stdout.isatty())
            _bar.add_task(what, total=total)
            _bar.start()
        _bar.update(_bar.task_ids[0], completed=n)
        if n >= total:
            close()
    return step


def close():
    global _bar
    if _bar:
        _bar.stop()
        _bar = None
