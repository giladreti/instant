# The frames given to the encoder (libMediaSDK.so has FFmpeg inside, so a preload cannot catch them). See video.sh
set pagination off
set breakpoint pending on
set print thread-events off
handle SIGPIPE SIGUSR1 nostop noprint
break avcodec_open2
run
python
import struct,os
inf=gdb.selected_inferior(); raw=lambda a,n: inf.read_memory(a,n).tobytes(); rd=lambda a,f: struct.unpack(f,raw(a,struct.calcsize(f)))
R=lambda r:int(gdb.parse_and_eval("$"+r))&(2**64-1)
gdb.execute("delete"); gdb.Breakpoint("avcodec_send_frame"); n=0; log=open("frames.txt","w")
while n<int(os.environ.get("NF","4")):
    gdb.execute("continue",to_string=True); f=R("rsi")
    if not f: break
    d=rd(f,"<8Q"); ls=rd(f+64,"<8i"); w,h,ns,fmt=rd(f+104,"<4i")
    if w<=0 or h<=0 or not d[0]: continue
    log.write(f"{n} {w}x{h} fmt {fmt} ls {ls[:4]} planes {sum(1 for x in d if x)}\n"); log.flush()
    for p in range(3):
        if d[p] and ls[p]>0:
            hh=h if p==0 else (h+1)//2; open(f"enc{n}_{p}.bin","wb").write(raw(d[p],ls[p]*hh))
    n+=1
gdb.execute("kill")
end
