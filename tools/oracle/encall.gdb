# Everything given to the encoders in a whole export: video.yuv, audio.f32 (interleaved) and calls.txt. GDBX=encall.gdb video.sh ...
set pagination off
set breakpoint pending on
set print thread-events off
handle SIGPIPE SIGUSR1 nostop noprint
break avcodec_open2
run
python
import struct,array
inf=gdb.selected_inferior(); raw=lambda a,n: inf.read_memory(a,n).tobytes(); rd=lambda a,f: struct.unpack(f,raw(a,struct.calcsize(f)))
R=lambda r:int(gdb.parse_and_eval("$"+r))&(2**64-1)
class Send(gdb.Breakpoint):
    def stop(self):
        f=R("rsi"); c=R("rdi")
        if not f: log.write(f"{c:x} flush\n"); return False
        d=rd(f,"<8Q"); ls=rd(f+64,"<8i"); w,h,ns,fmt=rd(f+104,"<4i"); pts,=rd(f+136,"<q"); tb=rd(f+152,"<2i")
        if w>0:
            z=2 if fmt not in (0,12) else 1
            log.write(f"{c:x} v {w}x{h} fmt {fmt} pts {pts} tb {tb} ls {ls[:3]} pict {rd(f+124,'<i')[0]}\n")
            for p in range(3):
                hh,ww=(h,w) if p==0 else ((h+1)//2,(w+1)//2); b=raw(d[p],ls[p]*hh) if d[p] else b""
                vid.write(b if ls[p]==ww*z else b"".join(b[y*ls[p]:y*ls[p]+ww*z] for y in range(hh)))
        else:
            log.write(f"{c:x} a n {ns} fmt {fmt} pts {pts} tb {tb}\n")
            a=[array.array("I",raw(p,4*ns)) for p in d if p]; b=array.array("I",[0])*(ns*len(a))
            for i,x in enumerate(a): b[i::len(a)]=x
            aud.write(b.tobytes())
        return False
class Open(gdb.Breakpoint):
    def stop(self):
        c=R("rdi"); k=rd(c+16,"<Q")[0]; k=k or R("rsi"); name=inf.read_memory(rd(k,"<Q")[0],24).tobytes().split(b"\0")[0].decode()
        log.write(f"{c:x} open {name}\n"); open(f"ctx_{name}_{c:x}.bin","wb").write(raw(c,1000)); log.flush(); return False
class Opt(gdb.Breakpoint):
    def stop(self):
        s=lambda a: a and inf.read_memory(a,200).tobytes().split(b"\0")[0].decode(errors="replace")
        log.write(f"av_opt_set {s(R('rsi'))} = {s(R('rdx'))}\n"); return False
log=open("calls.txt","w"); vid=open("video.yuv","wb"); aud=open("audio.f32","wb")
gdb.execute("delete"); Send("avcodec_send_frame"); Open("avcodec_open2"); Opt("av_opt_set")
gdb.execute("continue")
log.close(); vid.close(); aud.close()
end
