"""Insta360 stitching, step by step as MediaSDK does it."""
import os

if os.name == "nt":                            # in every process of ours, as numba cannot be loaded without it
    from . import system
    system.runtime()
