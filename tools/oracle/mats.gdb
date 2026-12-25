# Example: dump OpenCV Mats inside the SDK. B is the library's load address, so B + (address in IDA) is the live one
set pagination off
set breakpoint pending on
set print thread-events off
handle SIGPIPE SIGUSR1 nostop noprint
break _ZN3ins10Stabilizer14GyroStabilizerC2ENS0_8GYROTYPEENS0_10FILTERTYPEENS0_9VIDEOMODEE
run
python
import gdb, struct, json, os
inf=gdb.selected_inferior(); raw=lambda a,n: inf.read_memory(a,n).tobytes(); rd=lambda a,f: struct.unpack(f,raw(a,struct.calcsize(f)))
R=lambda r:int(gdb.parse_and_eval("$"+r))&(2**64-1)
B=(R("pc")-0x62db3e0)&~0xfff
SZ={0:1,1:1,2:2,3:2,4:4,5:4,6:8}; man={}
def mat(a):
    try: fl,dims,r,c,data=rd(a,"<IiiiQ")
    except Exception: return None
    if fl>>16!=0x42ff or dims!=2 or not data or r<1 or c<1 or r*c>5e7: return None
    step=rd(a+80,"<Q")[0]; es=SZ.get(fl&7,0)*(((fl>>3)&511)+1)
    if not es or step<c*es or step>1<<20: return None
    return fl&0xfff,r,c,step,data,es
def dump(tag,a):
    m=mat(a)
    if not m: return
    t,r,c,step,data,es=m
    try: b=b"".join(raw(data+y*step,c*es) for y in range(r)) if step!=c*es else raw(data,r*c*es)
    except Exception: return
    open(tag+".bin","wb").write(b); man[tag]=[t,r,c]
def scan(p,obj,n=8800):
    for o in range(0,n,8): dump(f"{p}_{o}",obj+o)
gdb.execute("delete")
def vecmat(tag,v):
    b,e=rd(v,"<QQ")
    for i in range(min(8,(e-b)//96)): dump(f"{tag}{i}",b+96*i)
N=int(os.environ.get("NF","5"))
GO,CA,CM,DF=0x5a2c6b0,0x61b49a0,0x61b99b0,0x69f5c50
g=gdb.Breakpoint("*%#x"%(B+GO)); 
for f in range(N):
    gdb.execute("continue",to_string=True); obj=R("rsi"); ret=rd(R("rsp"),"<Q")[0]; a5=R("r8")&0xffffffff; k=f"f{f}_"
    iv=rd(R("rdx"),"<iiQ"); v=iv[2]; beg=rd(v,"<QQ") if iv[0]&0x1f0000==0x50000 else (v,v+96)
    if True:
        for i,a in enumerate(range(beg[0],min(beg[1],beg[0]+4*96),96)): dump(k+f"img{i}",a)
    of=rd(obj+4400,"<Q")[0]; cnt=rd(obj+1256,"<i")[0]; dump(k+"in_6944",obj+6944); of0=raw(of,1000)
    g.enabled=False; cs=[gdb.Breakpoint("*%#x"%(B+x)) for x in (CA,CM)]; rb=gdb.Breakpoint("*%#x"%ret); seen=[]
    while True:
        gdb.execute("continue",to_string=True); pc=R("pc")-B
        if pc in (CA,CM):
            seen.append("calc" if pc==CA else "motion"); 
            if len(seen)==1: vecmat(k+"mask",obj+7960); dump(k+"a_raw",R("rsi")); dump(k+"b_raw",R("rdx"))
        else: break
    for b in cs+[rb]: b.delete()
    print("FRAME",f,"a5",a5,"counter",cnt,"calls",seen,"flag996",of0[996],"interval",rd(obj+1044,"<i")[0]); g.enabled=True
    for o in (2296,2392,2776,2872,3160,3256,6944): dump(k+str(o),obj+o)
    for o in (8,104,200): dump(k+f"of{o}",of+o)
    p=rd(of+920,"<Q")[0]; q=rd(of+936,"<Q")[0]; print("  fds count/interval",[rd(x+o,"<i")[0] for x in (p,q) for o in (200,32,160,168)])
    json.dump(man,open("man.json","w"))
end
kill
