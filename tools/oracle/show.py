"""Summarise a glcap capture: show.py DIR [-v] [SEQ...]"""
import json, sys
d = sys.argv[1]; v = "-v" in sys.argv; seqs = {int(a) for a in sys.argv[2:] if a.isdigit()}
for line in open(f"{d}/draws.jsonl"):
    r = json.loads(line)
    if seqs and r["seq"] not in seqs: continue
    o = r["out"]
    print(f"#{r['seq']} prog={r['prog']} sh={r['shaders']} {r['call']} n={r['count']} vp={r['viewport']} -> tex{o['tex']} {o['dim']} ifmt={o['ifmt']:#x} state={ {k:x for k,x in r['state'].items() if x} }")
    for k, u in r["uniforms"].items():
        if isinstance(u, dict): print(f"    {k}: tex{u['tex']} {u['dim']} ifmt={u['ifmt']:#x} min={u['min']:#x} mag={u['mag']:#x} wrap={u['wrap']} {u.get('blob')}")
        elif v: print(f"    {k}: {u}")
    if v: print("    attribs", {k: (a.get('blob'), a['size'], a['type'], a['stride'], a['off'], a.get('bytes')) for k, a in r["attribs"].items()}, "index", r.get("index"))
