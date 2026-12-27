"""The weights for kernels/resize.cl that a GPU without double precision cannot work out"""
from pathlib import Path

import numpy as np

KERNEL = Path(__file__).parent / "kernels" / "resize.cl"


def _axis(n, m):
    """For m places over n values: the value before each place, and the weight of the one after it"""
    at = (np.arange(m) + .5) * (n / m) - .5
    before = np.floor(at).astype(int)
    return before, (at - before).astype(np.float32)


def source(small, large):
    """The program text with `resize_float` from pictures of the size `small` to `large`"""
    (x, wx), (y, wy) = (_axis(n, m) for n, m in zip(small, large))
    inside = np.nonzero((x >= 0) & (x < small[0] - 1))[0]
    last = inside[-1] + 1 if len(inside) else 0
    array = lambda kind, name, v: f"constant {kind} {name}[] = {{{','.join(v)}}};\n"
    return (array("int", "COLUMN", map(str, x)) + array("int", "ROW", map(str, y)) + array("float", "COLUMN_W", (f"{float(v).hex()}f" for v in wx))
            + array("float", "ROW_W", (f"{float(v).hex()}f" for v in wy)) + f"#define TAIL_FROM {last - len(inside) % 4}\n#define TAIL_TO {last}\n" + KERNEL.read_text())
