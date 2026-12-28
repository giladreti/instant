# How the SDK chose the lens accessory (-camera_accessory_type -1): prints, in order, what every source and every step of
# the classifier returned, then stops the SDK. Addresses are IDA's. Env ACCMAT=1 also keeps the classifier's pictures;
# ACCGO=1 lets the export run on, to see whether anything chooses again.
set pagination off
set breakpoint pending on
set print thread-events off
handle SIGPIPE SIGUSR1 nostop noprint
break _ZN3ins18RenderModelCreator21DetectedAccessoryTypeERKSt6vectorINSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEEESaIS7_EESt10shared_ptrIN9arvrender5AssetEERKS7_
run
python
import gdb, struct, os
inf=gdb.selected_inferior(); raw=lambda a,n: inf.read_memory(a,n).tobytes(); rd=lambda a,f: struct.unpack("<"+f,raw(a,struct.calcsize("<"+f)))
R=lambda r:int(gdb.parse_and_eval("$"+r))&(2**64-1)
i32=lambda v:struct.unpack("<i",struct.pack("<I",v&0xffffffff))[0]
xmm=lambda:float(gdb.parse_and_eval("$xmm0.v4_float[0]"))
B=(R("pc")-0x4fdcfb0)&~0xfff
def say(*a): print("ACC",*a,flush=True)
def s(a): p,n=rd(a,"QQ"); return raw(p,min(n,2000)).decode("latin1") if n else "(empty)"
def mat(a):
    fl,d,r,c,p=rd(a,"IiiiQ"); return (hex(fl&0xfff),r,c,p,rd(a+80,"Q")[0] if d==2 else 0)
def mats(v): b,e=rd(v,"QQ"); return [mat(b+96*i) for i in range((e-b)//96)]
def keep(tag,m):
    t,r,c,p,st=m
    es=((int(t,16)>>3)+1)*{0:1,5:4,6:8}.get(int(t,16)&7,1)
    if os.environ.get("ACCMAT") and p: open(f"{tag}_{r}x{c}x{es}.bin","wb").write(b"".join(raw(p+y*st,c*es) for y in range(r)))
n=[0]
class Ret(gdb.Breakpoint):
    def __init__(self,name,f):
        self.nm,self.f,self.sp=name,f,R("rsp"); super().__init__("*%#x"%rd(self.sp,"Q")[0],internal=True)
    def stop(self):
        if R("rsp")!=self.sp+8: return False
        say(self.nm,"->",self.f()); self.enabled=False
        global old; old.append(self); return self.nm=="DetectedAccessoryType" and not os.environ.get("ACCGO")
old=[]
class In(gdb.Breakpoint):
    def __init__(self,addr,name,args=None,ret=None): super().__init__("*%#x"%(B+addr)); self.nm,self.a,self.r=name,args,ret; self.silent=True
    def stop(self):
        try:
            if self.a: say(self.nm,"(",self.a(),")")
            if self.r: k=self.r(); Ret(self.nm,k)
        except Exception as e: say(self.nm,"error",e)
        return False
eax=lambda:(lambda:i32(R("rax"))); al=lambda:(lambda:R("rax")&255)
gdb.execute("delete")
def getmeta():
    p=R("rsi"); return lambda:i32(rd(p,"i")[0])
def frames():
    v=R("rdx")
    def f():
        m=mats(v); n[0]+=1
        for k,x in enumerate(m): keep(f"frame{n[0]}_{k}",x)
        return R("rax")&255,[x[:3] for x in m]
    return f
def rate():
    p=R("rcx"); return lambda:rd(p,"f")[0]
def lens(): return i32(R("rdi"))
def string():
    p=R("rdi"); return lambda:s(p)
def head():
    p=R("rdi"); return lambda:s(p)[:60]+" ... "+s(p)[-40:]
def out(): return lambda:None
Ret("DetectedAccessoryType",eax())
In(0x603e1e0,"GetGuardDetectType",None,eax); In(0x603bef0,"GetOffsetState",None,eax)
In(0x4ffd240,"GetMetaAccessoryTypeByHall",None,eax); In(0x4ffd2a0,"GetEAccessoryTypeFromlensType",None,eax)
In(0x4ffe760,"GetMetaAccessoryType",None,getmeta)
In(0x4fdc110,"AlgDetectedAccessoryType",lambda:"",eax)
In(0x5002030,"GetFramesForAlgorithm",None,frames)
In(0x4ffef40,"ExtractVideoSamples",lambda:("ms",struct.unpack("<%dq"%((rd(R("rcx"),"QQ")[1]-rd(R("rcx"),"Q")[0])//8),raw(rd(R("rcx"),"Q")[0],rd(R("rcx"),"QQ")[1]-rd(R("rcx"),"Q")[0])),"files",(rd(R("rsi"),"QQ")[1]-rd(R("rsi"),"Q")[0])//32))
In(0x4fda1a0,"RunAlgoForProtector",lambda:("battery==2",R("rcx")&255,"offset_state",i32(R("r8")),"torch",rd(R("rsp")+8,"i")[0],"offset",s(R("rsi"))),eax)
In(0x5a9d2c0,"initProtectorClassify",lambda:("camera",i32(R("rdx"))),None)
In(0x59ce9f0,"LoadModel",lambda:os.path.basename(s(R("rsi"))),al)
In(0x5aae5e0,"compareOffsetWithStreamImgVote",lambda:"",head)
In(0x5aa9b10,"detect_under_water",lambda:"",head)
In(0x5aa6db0,"InvisibleDiveColorPrior",None,eax); In(0x5aa8b90,"InvisibleDive",None,eax)
In(0x5aae1e0,"compareOffsetWithStreamImgVoteImpl",None,eax)
In(0x5aaaed0,"compareOffset",None,lambda:(lambda p,q:(lambda:(rd(p,"i")[0],rd(q,"f")[0])))(R("rcx"),R("r8")))
In(0x5aa6370,"compareUsingDisparity",None,eax)
In(0x59cf9a0,"classify_on_belt",lambda:[x[:3] for x in mats(R("rsi"))],al)
In(0x59cfc26,"  belt svm",lambda:xmm()); In(0x59d0e50,"Classify (bottom)",None,al)
In(0x59d4920,"DetectUnderWater",None,al); In(0x59d0cf0,"  colour rate",None,rate)
In(0x4fd6360,"LensTypeToCameraAccessoryType",lens,eax)
def hog():
    h=rd(R("rdi")+688,"Q")[0]; return ("win",rd(h+8,"2i"),"block",rd(h+16,"2i"),"stride",rd(h+24,"2i"),"cell",rd(h+32,"2i"),"bins",rd(h+40,"i")[0],"gamma",raw(h+72,1)[0],"image",mat(R("rsi"))[:3])
In(0x59cf740,"  hog",hog)
end
continue
kill
