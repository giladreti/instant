"""Load the SDK library into an IDA database without auto-analysis (it exports its symbols)."""
import os, sys, time
sys.path.insert(0, os.path.expanduser("~/ida-pro-9.5/idalib/python"))
import idapro
t = time.time()
print("open", idapro.open_database(sys.argv[1], False))
import ida_hexrays, idautils, ida_funcs, idc
print("hexrays", ida_hexrays.init_hexrays_plugin(), time.time() - t)
print("names", sum(1 for _ in idautils.Names()), "funcs", ida_funcs.get_func_qty())
idapro.close_database(True)
print("saved", time.time() - t)
