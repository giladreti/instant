#!/bin/bash
# Run the reference SDK on a clip and keep its frames, log and (CAP=1) GL capture.
#   sdk.sh OUTDIR IN FRAMES [sdk options...]      FRAMES: 0-1-2 (frame indices)
# Env: SZ=1024x512  ST=template|optflow|dynamicstitch|aistitch  CAP=1  CAPMAX=n  T=seconds  MEM=3500M  PRELOAD=extra.so  GDB=script.gdb
root=$(cd "$(dirname "$0")/../.." && pwd)
R=$root/.sdk/sdk; here=$(dirname "$(realpath "$0")")
out=$1; in=$(realpath "$2"); fr=$3; shift 3
mkdir -p "$out"; out=$(realpath "$out"); cd "$out" || exit 1; ulimit -c 0
export XDG_CACHE_HOME=$root/.sdk/cache; mkdir -p "$XDG_CACHE_HOME"
pre=${PRELOAD:-}; [ -n "$CAP" ] && { mkdir -p gl; export GLCAP_DIR=$out/gl GLCAP_MAX=${CAPMAX:-60}; pre="$root/.sdk/glcap.so $pre"; }
exec "$here/slot.sh" systemd-run --user --scope -q -p MemoryMax=${MEM:-3500M} -p MemorySwapMax=0 timeout --kill-after=3s ${T:-60}s \
  env ${pre:+LD_PRELOAD="$pre"} LD_LIBRARY_PATH="$root/.sdk/lib:$R/lib" MALLOC_ARENA_MAX=2 \
  ${GDB:+gdb -q -batch -x "$GDB" --args} $R/bin/MediaSDKTest -model_root_dir "$R/bin/models/" -enable_soft_decode -enable_soft_encode -disable_cuda \
  -output_size ${SZ:-1024x512} --log_level ${LOG:-info} -inputs "$in" -image_sequence_dir "$out/" -image_type png \
  -export_frame_index "$fr" -stitch_type ${ST:-optflow} "$@" > log 2>&1
