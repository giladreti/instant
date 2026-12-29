#!/bin/bash
# The stitched pictures, made with the instant command itself: stitch.sh [NAME...], all of them without names. What is there already is left.
# The places are those of ../settings.sh, INSTANT_SDK (for the AI stitch), SLOT (a command to run heavy work through)
here=$(dirname "$(realpath "$0")"); . "$here/../settings.sh"; D=$FILM_DATA; C=$FILM_CLIPS; T=$D/tmp; mkdir -p "$D" "$T"; only=" $* "
# r NAME CLIP FRAME FRAMES-BEFORE options: one picture, NAME.jpg (NAME.png if the name says so). The seam search builds on the frames before
r() { local n=$1 c=$2 f=$3 b=$4; shift 4; [ "$only" = "  " ] || [[ $only == *" $n "* ]] || return 0; local to=$D/$n; [[ $n == *.png ]] || to=$to.jpg; [ -s "$to" ] && return 0
  rm -rf "$T/$n"; $SLOT ${PY:-python} -m instant frames "$(ls "$C"/VID_*_$c.insv)" "$T/$n" --start $((f - b)) --count $((b + 1)) "$@" || { echo "$n failed"; return 1; }
  if [[ $n == *.png ]]; then mv "$T/$n/$f.png" "$to"; else ffmpeg -v error -y -i "$T/$n/$f.png" -q:v 2 -pix_fmt yuvj444p "$to"; fi; rm -rf "$T/$n"; echo "$n $(stat -c %s "$to")"; }
near="--view perspective --yaw 83.4 --pitch -33 --fov 45 --size 1920x1080 --no-denoise"
r hand_template 086 1160 0 $near --stitch template
r hand_optflow 086 1160 6 $near
r hand_ai 086 1160 6 $near --stitch sdk-ai
r hero 075 140 4
r hero_vivid 075 140 0 --enhance vivid
r hero_hdr 075 140 0 --look hdr
r hero_bw 075 140 0 --look bw
r violet.png 025 600 4 --no-defringe
r not_violet.png 025 600 4
r sun_apart 031 7100 4 --no-fusion
r sun_even 031 7100 4 --fusion
