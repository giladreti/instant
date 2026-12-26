#!/bin/bash
# slot.sh COMMAND...: run a heavy command when one of two places is free, so that parallel work cannot fill the memory
# Inside such a command it adds no place of its own, so a few short runs can share one.
[ -n "$INSV_SLOT" ] && exec "$@"
d=${XDG_RUNTIME_DIR:-/tmp}
while :; do
  for i in 1 2; do
    exec 9>"$d/insv-slot-$i"
    if flock -n 9; then INSV_SLOT=1 "$@" 9>&-; exit $?; fi
  done
  sleep .3
done
