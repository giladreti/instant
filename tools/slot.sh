#!/bin/bash
# slot.sh COMMAND...: run a heavy command when one of two places is free, so that parallel work cannot fill the memory
# Inside such a command it adds no place of its own, so a few short runs can share one.
[ -n "$INSTANT_SLOT" ] && exec "$@"
d=${XDG_RUNTIME_DIR:-/tmp}
exec 8>"$d/instant-slot-door"
flock 8                          # only the first in line looks for a place; the others wait here, in the order they came
while :; do
  for i in 1 2; do
    exec 9>"$d/instant-slot-$i"
    if flock -n 9; then exec 8>&-; INSTANT_SLOT=1 "$@" 9>&-; exit $?; fi
  done
  sleep .3
done
