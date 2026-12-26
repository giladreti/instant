#!/bin/bash
# The SDK's own video export: OUTDIR/out.mp4 and log, with CAP=1 its GL draws too.
#   video.sh OUTDIR IN [sdk options...]        Env: as sdk.sh. ENC=n: stop after n frames and keep them as the encoder got
#   them, encN_P.bin (plane P of frame N, rows of the width in frames.txt)
#   ENC=1 GDBX=encall.gdb: the whole export, with all that its encoders get
root=$(cd "$(dirname "$0")/../.." && pwd)
R=$root/.sdk/sdk; out=$1; in=$(realpath "$2"); shift 2
mkdir -p "$out"; out=$(realpath "$out"); ulimit -c 0
export XDG_CACHE_HOME=$root/.sdk/cache LD_LIBRARY_PATH="$root/.sdk/lib:$R/lib" MALLOC_ARENA_MAX=2
sdk=("$R/bin/MediaSDKTest" -model_root_dir "$R/bin/models/" -enable_soft_decode -enable_soft_encode -disable_cuda
  -output_size "${SZ:-1024x512}" --log_level "${LOG:-info}" -inputs "$in" -output "$out/out.mp4" -stitch_type "${ST:-optflow}" "$@")
run=(env)
if [ -n "$GDB" ]; then run=(env gdb -q -batch -x "$GDB" --args)
elif [ -n "$ENC" ]; then run=(env NF="$ENC" gdb -q -batch -x "$root/tools/oracle/${GDBX:-enc.gdb}" --args)
elif [ -n "$CAP" ]; then mkdir -p "$out/gl"; run=(env GLCAP_DIR="$out/gl" GLCAP_MAX="${CAPMAX:-60}" LD_PRELOAD="$root/.sdk/glcap.so"); fi
here=$(dirname "$(realpath "$0")"); cd "$out" || exit 1
exec "$here/slot.sh" systemd-run --user --scope -q -p MemoryMax="${MEM:-3500M}" -p MemorySwapMax=0 timeout --kill-after=3s "${T:-60}s" "${run[@]}" "${sdk[@]}" > log 2>&1
