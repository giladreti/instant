# What the colour sliders work on, inside the SDK (see mats.gdb): their object, the table before and after, the picture before
# and after, for NF calls. GDB=tools/oracle/color.gdb tools/oracle/sdk.sh ... or video.sh ...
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
def dump(tag,a):
    try: fl,dims,r,c,data=rd(a,"<IiiiQ")
    except Exception: return
    if fl>>16&0xfff!=0x2ff or dims!=2 or not data or r<1 or c<1: return
    step=rd(a+80,"<Q")[0]; n=c*SZ[fl&7]*(((fl>>3)&511)+1)
    open(tag+".bin","wb").write(b"".join(raw(data+y*step,n) for y in range(r))); man[tag]=[fl&0xfff,r,c]
    json.dump(man,open("man.json","w"))
gdb.execute("delete")
RUN,GLOB8,GLOB16,LOC8,LOC16=0x64936e0,0x6463e60,0x64642d0,0x6464740,0x6464830
bs=[gdb.Breakpoint("*%#x"%(B+x)) for x in (RUN,GLOB8,GLOB16,LOC8,LOC16)]
def ret():
    b=gdb.Breakpoint("*%#x"%rd(R("rsp"),"<Q")[0],temporary=True); gdb.execute("continue",to_string=True)
n=-1
while n<int(os.environ.get("NF","1")):
    gdb.execute("continue",to_string=True)
    try: pc=R("pc")-B
    except gdb.error: break
    if pc==RUN:
        n+=1; k=f"f{n}_"
        if n>=int(os.environ.get("NF","1")): break
        obj=R("rsi"); open(k+"obj.bin","wb").write(raw(obj,2200)); dump(k+"in",R("rdx")); dump(k+"gray",obj+128); dump(k+"smooth",obj+224)
    elif pc in (GLOB8,GLOB16): m=R("rdx"); dump(k+"lut0",m); ret(); dump(k+"lut1",m)
    else: m=R("rdx"); dump(k+"loc0",m); ret(); dump(k+"loc1",m)
print("base %#x frames %d"%(B,n))
end
kill
