"""cmp.py OURS SDK [OURS SDK ...]: folders of N.png; per frame the pixels that differ and the largest difference"""
import sys; from pathlib import Path; import numpy as np; from PIL import Image
R=lambda p:np.asarray(Image.open(p).convert("RGB")).astype(int)
for a,b in zip(sys.argv[1::2],sys.argv[2::2]):
    f=sorted((int(p.stem) for p in Path(b).glob("*.png") if (Path(a)/p.name).exists())); r=[]
    for i in f: d=np.abs(R(f"{a}/{i}.png")-R(f"{b}/{i}.png")).max(-1); r.append((i,int((d>0).sum()),int(d.max())))
    print(Path(b).parent.name+"/"+Path(b).name,"(frame, pixels differing, max):",r)
