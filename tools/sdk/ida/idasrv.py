"""Decompiler service: keeps the SDK library open in headless IDA and answers on a unix socket.
Start:  .sdk/idavenv/bin/python tools/sdk/ida/idasrv.py &      Ask: tools/sdk/ida/ask.py [-l] [-a] REGEX|0xADDR ...
-e CODE runs python in the server, with `db` the ida_domain Database. Auto-analysis stays off; function bounds come from .eh_frame."""
import sys, re, os, socket, struct, json, traceback
from ida_domain import Database
from ida_domain.database import IdaCommandOptions
db = Database.open(".sdk/ida/libMediaSDK.so.i64", IdaCommandOptions(auto_analysis=False), save_on_close=False)
import ida_hexrays, idautils, ida_funcs, idc, ida_auto, ida_bytes, ida_segment, ida_ua, idaapi, ida_nalt
ida_auto.enable_auto(False)
ida_hexrays.init_hexrays_plugin()

def bounds():
    f = open(".sdk/ida/libMediaSDK.so", "rb").read()
    hdr, eh = 0xde5d00, 0x95d310
    n = struct.unpack_from("<I", f, hdr + 8)[0]
    out = {}
    for i in range(n):
        a, b = struct.unpack_from("<ii", f, hdr + 12 + 8 * i)
        fde = hdr + b
        cie = fde + 4 - struct.unpack_from("<I", f, fde + 4)[0]
        size = struct.unpack_from("<I", f, fde + 12)[0]
        out[(hdr + a) & (2**64 - 1)] = size
    return out
B = bounds()
print("functions", len(B), flush=True)
sd = idc.get_inf_attr(idc.INF_SHORT_DN)
names = [(ea, n, idc.demangle_name(n, sd) or n) for ea, n in idautils.Names()]

def mk(ea):
    if ida_funcs.get_func(ea) or ea not in B: return
    end = ea + B[ea]; p = ea
    ida_bytes.del_items(ea, 0, B[ea])
    work = [ea]; seen = set()
    while work:
        p = work.pop()
        while ea <= p < end and p not in seen:
            seen.add(p)
            n = idc.create_insn(p)
            if not n: break
            ins = ida_ua.insn_t(); ida_ua.decode_insn(ins, p)
            for x in idautils.CodeRefsFrom(p, 0):
                if ea <= x < end: work.append(x)
            if ins.get_canon_feature() & idaapi.CF_STOP: break
            p += n
    ida_funcs.add_func(ea, end)

def dec(ea):
    mk(ea)
    for x in {x for h in range(ea, ea + B.get(ea, 0)) if ida_bytes.is_code(ida_bytes.get_flags(h)) for x in idautils.CodeRefsFrom(h, 0)}:
        if x in B: mk(x)
    f = ida_funcs.get_func(ea)
    if f: ida_auto.plan_and_wait(f.start_ea, f.end_ea)     # stack analysis and switch tables, this function only
    ida_hexrays.mark_cfunc_dirty(ea)
    return str(ida_hexrays.decompile(ea))

DECL = re.compile(r"^\s+[\w:<>,\s\*\(\)&]+?\*?\s?\(?\*?\w+(\[\w+\])*(\)\([^;]*\))?; // (\[|[a-z]+\d*).*\n", re.M)
def clean(t):                # drop the local variable list and blank lines
    return re.sub(r"\n\s*\n", "\n", DECL.sub("", t))
def vt(ea, n=8):             # vtable entries
    for i in range(n):
        p = idc.get_qword(ea + 8 * i); print(i, hex(p), next((d for e, _, d in names if e == p), ""), B.get(p))
def answer(args):
    o = []; ls = "-l" in args; asm = "-a" in args; lim = 400
    for a in args:
        if a.startswith("-"): continue
        if a.startswith("0x"): hits = [(int(a, 16), "", next((d for e, _, d in names if e == int(a, 16)), ""))]
        else:
            r = re.compile(a); hits = [h for h in names if r.search(h[2])]
        for ea, n, d in hits[:lim]:
            o.append(f"// ==== {ea:#x} [{B.get(ea, 0)}] {d}")
            if ls: continue
            try:
                if asm:
                    mk(ea); o += [f"{h:#x} {idc.generate_disasm_line(h, 0)}" for h in idautils.Heads(ea, ea + B[ea])]
                else: o.append(clean(dec(ea)) if "-f" not in args else dec(ea))
            except Exception as e: o.append(f"// failed: {e}")
    return "\n".join(o) + "\n"

P = ".sdk/ida/sock"
if os.path.exists(P): os.unlink(P)
s = socket.socket(socket.AF_UNIX); s.bind(P); s.listen(4)
print("ready", flush=True)
while True:
    c, _ = s.accept()
    try:
        q = json.loads(c.makefile().readline())
        if q == ["quit"]: break
        if q and q[0] == "-e":      # evaluate python in the server
            import io, contextlib
            b = io.StringIO()
            with contextlib.redirect_stdout(b): exec(q[1], dict(globals()))
            c.sendall(b.getvalue().encode()); continue
        c.sendall(answer(q).encode())
    except Exception: c.sendall(traceback.format_exc().encode())
    finally: c.close()
db.close()
