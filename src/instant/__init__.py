"""Insta360 stitching, step by step as MediaSDK does it."""
import os

for _name in ("SDK", "PARALLAX", "DECODE", "MODELS"):                       # the names until December 2026, when this was called insv
    if f"INSV_{_name}" in os.environ:
        os.environ.setdefault(f"INSTANT_{_name}", os.environ[f"INSV_{_name}"])
