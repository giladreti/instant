"""Asks for a folder of clips in a window, for people who start instant with a double-click"""
import os
from pathlib import Path

from . import programs, system


def _last():
    return programs.home().with_name("folder.txt")


def videos():
    """The folder that the system calls the person's videos, wherever they moved it"""
    if system.WINDOWS:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
                return Path(os.path.expandvars(winreg.QueryValueEx(k, "My Video")[0]))
        except OSError:
            pass
    return Path.home() / "Videos"


def exports():
    return videos() / "instant"


def folder():
    try:
        import tkinter
        from tkinter import filedialog
        root = tkinter.Tk()
    except Exception as e:                     # there is no tkinter, or no screen
        raise ValueError(f"no window can be shown here ({e}); name the folder instead: instant web FOLDER") from None
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        before = _last().read_text(encoding="utf-8")
    except OSError:
        before = ""
    there = filedialog.askdirectory(parent=root, title="Choose the folder with your Insta360 clips (only folders are shown here, not the clips)", initialdir=before if Path(before or "?").is_dir() else videos(), mustexist=True)
    root.destroy()
    if not there:
        raise ValueError("no folder was chosen")
    _last().parent.mkdir(parents=True, exist_ok=True)
    _last().write_text(str(there), encoding="utf-8")
    return Path(there)
