# What goes into and comes out of the SDK's two filter networks, for NF calls of each (never the model itself):
#   lutN_in/_out  colour plus: 256x256 BGR and the 1089x33 table      infN_in/_out  defringe: the network's input and result
#   fringeN_in/_out  the picture around defringe; man.json has types and sizes, and per picture the detector's flags
# GDB=$PWD/tools/oracle/nets.gdb NF=6 tools/oracle/sdk.sh ... -enable_defringe -enable_colorplus
set pagination off
set breakpoint pending on
set print thread-events off
handle SIGPIPE SIGUSR1 nostop noprint
python
import gdb, struct, json, os
inf=gdb.selected_inferior(); raw=lambda a,n: inf.read_memory(a,n).tobytes(); rd=lambda a,f: struct.unpack(f,raw(a,struct.calcsize(f)))
R=lambda r:int(gdb.parse_and_eval("$"+r))&(2**64-1)
SZ={0:1,1:1,2:2,3:2,4:4,5:4,6:8,7:2}; man={}; n={"lut":0,"inf":0,"fringe":0}; NF=int(os.environ.get("NF","1"))
def dump(tag,a):
    fl,dims,r,c,data=rd(a,"<IiiiQ")
    if fl>>16!=0x42ff or dims!=2 or not data: man[tag]=None; return
    step=rd(a+80,"<Q")[0]; w=c*SZ[fl&7]*(((fl>>3)&511)+1)
    open(tag+".bin","wb").write(b"".join(raw(data+y*step,w) for y in range(r))); man[tag]=[fl&0xfff,r,c]
class Ret(gdb.Breakpoint):
    def __init__(s,k,a,flag=0,obj=0):
        super().__init__("*%#x"%rd(R("rsp"),"<Q")[0],internal=True,temporary=False); s.k,s.a,s.flag,s.obj=k,a,flag,obj; s.thread=gdb.selected_thread().num
    def stop(s):
        dump(s.k+"_out",s.a)
        if s.flag:
            det=rd(s.obj+624,"<Q")[0]
            man[s.k+"_on"]=rd(s.flag,"<B")[0]; man[s.k+"_detector"]=[list(rd(det,"<8i")),rd(det+32,"<B")[0],list(rd(det+36,"<2f"))]
        json.dump(man,open("man.json","w")); s.enabled=False; return False
class At(gdb.Breakpoint):
    def __init__(s,name,k): super().__init__(name); s.k=k
    def stop(s):
        i=n[s.k]; n[s.k]+=1
        if i>=NF: return False
        k=f"{s.k}{i}"; dump(k+"_in",R("rsi"))
        if s.k=="fringe": man[k+"_detect"]=R("r8")&1; Ret(k,R("rdx"),R("rcx"),R("rdi"))
        else: Ret(k,R("rdx"))
        return False
At("_ZN3bva13MNNColorplus10RunAutoLutERKN2cv3MatEPS2_","lut")
At("_ZN3bva16MNNDefringeInfer16RunDefringeInferERKN2cv3MatEPS2_","inf")
At("_ZN3bac16DefringeInstance11RunDefringeERKN2cv3MatERS2_Rbb","fringe")
end
run
