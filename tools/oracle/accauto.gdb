# What the SDK's own search for an accessory (-camera_accessory_type -1) looks at, step by step. Environment: FULL=1 also keeps the whole pictures, else their md5
# FORCE='onbelt water cube' makes these three checks say yes, to see what comes after them; torch: as if the lamp was on
set pagination off
set breakpoint pending on
set print thread-events off
handle SIGPIPE SIGUSR1 nostop noprint
break ins::RenderModelCreator::DetectedAccessoryType
run
python
import gdb, struct, json, os, hashlib
inf=gdb.selected_inferior(); raw=lambda a,n: inf.read_memory(a,n).tobytes(); rd=lambda a,f: struct.unpack(f,raw(a,struct.calcsize(f)))
R=lambda r:int(gdb.parse_and_eval("$"+r))&(2**64-1)
FL=lambda r:float(gdb.parse_and_eval("$"+r+".v4_float[0]"))
B=(R("pc")-0x4fdcfb0)&~0xfff; ret=gdb.newest_frame().older().pc()
SZ={0:1,1:1,2:2,3:2,4:4,5:4,6:8}; man={}; log=[]; FULL=os.environ.get("FULL")
def dump(tag,a,big=False):
    fl,dims,r,c,data=rd(a,"<IiiiQ")
    if fl>>16!=0x42ff or not data or r<1 or c<1: man[tag]=None; return
    step=rd(a+80,"<Q")[0]; es=SZ[fl&7]*(((fl>>3)&511)+1)
    b=raw(data,r*c*es) if step==c*es else b"".join(raw(data+y*step,c*es) for y in range(r))
    man[tag]=[fl&0xfff,r,c,hashlib.md5(b).hexdigest()]
    if not big or FULL: open(tag+".bin","wb").write(b)
def mats(tag,v,big=False):
    b,e=rd(v,"<QQ")
    for i in range((e-b)//96): dump(f"{tag}{i}",b+96*i,big)
def nums(tag,v,t="f4"):
    b,e=rd(v,"<QQ"); open(tag+".bin","wb").write(raw(b,e-b) if e>b else b"")
def text(a):
    p,n=rd(a,"<QQ"); return raw(p,n).decode() if n else ""
n={}
def nth(k): n[k]=n.get(k,-1)+1; return f"{k}{n[k]}"
def run_in():
    if "torch" in os.environ.get("FORCE",""): inf.write_memory(R("rsp")+8,b"\1")
    t=nth("run"); mats(t+"_pic",R("rdi"),True)
    log.append([t,text(R("rsi")),R("ecx")&255,R("r8d"),rd(R("rsp")+8,"<B")[0]]); return lambda: log.append([t,"type",R("eax")])
def hog_in():
    t=nth("hog"); dump(t+"_pic",R("rsi")); v=R("rdx"); return lambda: nums(t,v)
def ssim_in():
    t=nth("ssim"); sp=R("rsp"); s=R("rsi"); at,best,score=R("rcx"),R("r8"),R("r9"); a,b=rd(sp+8,"<QQ")
    p,q=rd(s,"<QQ"); names=[text(x) for x in range(p,q,32)]
    def out():
        mats(t+"_left",a); mats(t+"_right",b); nums(t+"_score",score); log.append([t,names,rd(at,"<i")[0],rd(best,"<f")[0]])
    return out
def belt_in():
    t=nth("belt"); a,b,s=R("rsi"),R("rdx"),R("rcx"); p,q=rd(s,"<QQ"); names=[text(x) for x in range(p,q,32)]; log.append([t,names,R("r9")&255])
    def out(): mats(t+"_left",a); mats(t+"_right",b)
    return out
def color_in():
    t=nth("color"); mats(t+"_pic",R("rsi")); mats(t+"_mask",R("rdx")); p=R("rcx"); return lambda: log.append([t,rd(p,"<f")[0]])
def disp_in():
    t=nth("disp"); far=FL("xmm0"); [dump(t+f"_in{i}",R(r)) for i,r in enumerate(("rsi","rdx","rcx","r8"))]
    a,b=R("r9"),rd(R("rsp")+8,"<Q")[0]
    def out(): nums(t+"_move",a); nums(t+"_rich",b); log.append([t,far])
    return out
def pair_in():
    t=nth("pair"); v,ok=R("rcx"),R("r8"); sp=R("rsp"); flags=[R("r9")&255]+[rd(sp+8+8*i,"<B")[0] for i in range(4)]; far=FL("xmm0")
    b=rd(v,"<Q")[0]; which=rd(b,"<ii")
    return lambda: log.append([t,which,far,flags,R("eax")-(R("eax")>>31<<32),rd(ok,"<B")[0]])
def yes(k):
    def f():
        t=nth(k)
        def out():
            log.append([t,R("al")])
            if k in os.environ.get("FORCE","").split(): gdb.execute("set $rax=1")
        return out
    return f
def score_in():
    a=R("rsp"); t=nth("structure"); p=R("rdi"); g=[R(r) for r in ("ecx","r8d","r9d")]; dump(t+"_pic",R("rdx")); return lambda: log.append([t,g,rd(p,"<ii")])
AT={0x4fda1a0:run_in,0x59cf740:hog_in,0x5aa1d30:ssim_in,0x5aa0960:belt_in,0x59d0cf0:color_in,0x5aa5f60:disp_in,0x5aa6370:pair_in,0x59d0e50:yes("cube"),0x59cf9a0:yes("onbelt"),0x59d4920:yes("water"),0x5a99ed0:score_in}
POINT={0x59cfc26,0x59d11f2}                    # the classifier's answer, before the limit
gdb.execute("delete")
for a in [*AT,*POINT]: gdb.Breakpoint("*%#x"%(B+a))
stack=[]; E={0:gdb.Breakpoint("*%#x"%ret)}; top=R("rsp")
while True:
    gdb.execute("continue",to_string=True)
    try: pc,sp=R("pc"),R("rsp")
    except Exception: break
    if pc==ret and sp>top: log.append(["chosen",R("eax")]); break
    while stack and pc==stack[-1][0] and sp==stack[-1][1]+8:
        _,_,f,bp=stack.pop(); f(); bp.delete(); break
    if pc-B in POINT: log.append(["score",FL("xmm0")])
    if pc-B in AT:
        f=AT[pc-B](); r=rd(sp,"<Q")[0]; stack.append((r,sp,f,gdb.Breakpoint("*%#x"%r)))
json.dump([man,log],open("steps.json","w"))
end
kill
quit
