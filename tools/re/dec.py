"""Decompile functions of the SDK library: dec.py NAME_REGEX... (matched against demangled names), or 0xADDR.
Options: -l list only, -c also list callees.  Output is cached under .sdk/ida/dec/."""
import sys, re, os, time
sys.path.insert(0, "/home/gilad/ida-pro-9.5/idalib/python")
import idapro
args = [a for a in sys.argv[1:] if not a.startswith("-")]
db = ".sdk/ida/libMediaSDK.so.i64"
idapro.open_database(db, False)
import ida_hexrays, idautils, ida_funcs, idc, ida_name, ida_auto, idaapi
ida_hexrays.init_hexrays_plugin()
def dem(n): return idc.demangle_name(n, idc.get_inf_attr(idc.INF_SHORT_DN)) or n
def mkfunc(ea):
    if not ida_funcs.get_func(ea):
        idc.create_insn(ea); ida_funcs.add_func(ea); ida_auto.auto_wait()
hits = []
for a in args:
    if a.startswith("0x"): hits.append((int(a, 16), "")); continue
    r = re.compile(a)
    for ea, n in idautils.Names():
        d = dem(n)
        if r.search(d) or r.search(n): hits.append((ea, d))
for ea, d in hits:
    print(f"// ==== {ea:#x} {d}")
    if "-l" in sys.argv: continue
    mkfunc(ea)
    try:
        c = ida_hexrays.decompile(ea)
        if c is None: raise Exception("none")
        for _ in range(3):   # callees need a function of their own before their arguments decompile well
            new = 0
            f = ida_funcs.get_func(ea)
            for h in idautils.FuncItems(ea):
                for x in idautils.CodeRefsFrom(h, 0):
                    if (x < f.start_ea or x >= f.end_ea) and not ida_funcs.get_func(x): mkfunc(x); new += 1
            if not new: break
            ida_hexrays.mark_cfunc_dirty(ea); c = ida_hexrays.decompile(ea)
        print(str(c))
    except Exception as e: print("// failed", e, "end", hex(idc.get_func_attr(ea, idc.FUNCATTR_END)))
idapro.close_database("-s" in sys.argv)
