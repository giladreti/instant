#!/bin/bash
# The moving pictures, made with the instant command itself: footage.sh [NAME...], all of them without names. What is there already is left.
# FILM_DATA/seq/NAME/FRAME.jpg, one for each frame of the clip. To swap a clip, change its line here and the frames in page/film.js.
# FULL=1: the whole spheres for the final film, 5760x2880 into FILM_DATA/full; else 2880x1440 for the rough cut into FILM_DATA/seq
here=$(dirname "$(realpath "$0")"); . "$here/../settings.sh"; D=$FILM_DATA; C=$FILM_CLIPS; only=" $* "; PANO=2880x1440 FLAT=1920x1080; [ "$FULL" ] && PANO=5760x2880
# r NAME CLIP FIRST COUNT options: in pieces of about a minute; the seam search builds on 4 frames before each
r() { local n=$1 c=$2 f=$3 k=$4 a m b; shift 4; to=seq; [ "$FULL" ] && { [ "$2" = $PANO ] || return 0; to=full; }; [ "$only" = "  " ] || [[ $only == *" $n "* ]] || return 0; mkdir -p "$D/$to/$n"
  for ((a = f; a < f + k; a += 100)); do m=$((f + k - a < 100 ? f + k - a : 100)); [ -s "$D/$to/$n/$((a + m - 1)).jpg" ] && continue; b=$((a < 4 ? a : 4)); rm -rf "$D/tmp/$to$n"
    $SLOT nice bash -c '"$@" > /dev/null && ffmpeg -v error -y -start_number '$a' -i "'"$D/tmp/$to$n"'/%d.png" -q:v 3 -pix_fmt yuvj444p -start_number '$a' "'"$D/$to/$n"'/%d.jpg"' x ${PY:-python} -m instant frames "$(ls "$C"/VID_*_$c.insv)" "$D/tmp/$to$n" --start $((a - b)) --count $((m + b)) "$@" || { echo "$n failed"; return 1; }
    rm -rf "$D/tmp/$to$n"; done; echo "$n $(du -sh "$D/$to/$n" | cut -f1)"; }
r hero 075 140 330 --size $PANO --enhance vivid
r plain 075 140 130 --size $PANO
r walk 026 420 120 --size $PANO
r walk 026 540 530 --size $PANO
r hand 086 1150 110 --size $FLAT --view perspective --yaw 83.4 --pitch -33 --fov 45 --no-denoise
r fogged 067 6414 160 --size $FLAT --view perspective --yaw 27 --pitch -9 --fov 54
r defogged 067 6414 160 --size $FLAT --view perspective --yaw 27 --pitch -9 --fov 54 --defog 100
r crowd 079 4090 181 --size $PANO
