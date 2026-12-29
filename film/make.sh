#!/bin/bash
# The whole film, music and all, from FILM_DATA:   make.sh rough|final [SCENE...]
#   rough: 960x540, 30 frames a second -> FILM_OUT/rough_cut.mp4       final: 1920x1080, 60 -> FILM_OUT/walkthrough.mp4, and for git walkthrough_small.mp4 (under 95 MB) and walkthrough.jpg
# Pieces that are there are left. Name the scenes (1 to 11) that changed and they are drawn anew and joined into the rest. They are drawn a minute's worth at a time, each time waiting for a turn in SLOT.
export film=$(dirname "$(realpath "$0")"); . "$film/settings.sh"; export out=$FILM_OUT kind=$1; shift; mkdir -p "$out"
case $kind in rough) R=30 step=8 Q="scale=.5&fps=30&parts=8" crf=19;; final) R=60 step=2 Q="fps=60&parts=8&full=1" crf=15;; *) head -5 "$0"; exit 1;; esac; export R Q crf
exec 9> "$out/lock"; flock 9      # one at a time: they share the folder
L=($($PY "$film/script.py" --lengths)) || exit 1; $PY "$film/script.py" || exit 1
for s in "$@"; do rm -f "$out/${kind}_$(printf %02d $s)"_*.mp4; done
if ! curl -s -o /dev/null "http://127.0.0.1:$FILM_PORT/page/film.html"; then $PY "$film/serve.py" & trap "kill $!" EXIT; sleep 2; fi
piece() {      # first second, last, file
  local d=$out/frames_$$; mkdir -p "$d"; rm -f "$out"/[0-9][0-9][0-9][0-9][0-9].jpg; T=${T:-900} nice "$film/draw.sh" cut "from=$(($1 * R))&to=$(($2 * R))&$Q" || return 1; mv "$out"/[0-9][0-9][0-9][0-9][0-9].jpg "$d"
  nice ffmpeg -v error -y -framerate $R -start_number $(($1 * R)) -i "$d/%05d.jpg" -vf scale=out_color_matrix=bt709:out_range=tv -c:v libx264 -preset medium -crf $crf -pix_fmt yuv420p -color_range tv -colorspace bt709 -color_primaries bt709 -color_trc bt709 "$3.part.mp4" && mv "$3.part.mp4" "$3"; rm -r "$d"; }
export -f piece; at=0; i=0; : > "$out/$kind.txt"
todo=(); for n in "${L[@]}"; do i=$((i + 1))
  for ((s = 0; s < n; s += step)); do e=$((s + step < n ? s + step : n)); p=$out/${kind}_$(printf %02d_%02d $i $s).mp4; echo "file '$p'" >> "$out/$kind.txt"; [ -s "$p" ] || todo+=($((at + s)) $((at + e)) "$p"); done; at=$((at + n)); done
while [ ${#todo[@]} -gt 0 ]; do      # as many in one turn as begin within 50 seconds
  $SLOT bash -c 'SECONDS=0; while [ $# -gt 0 ] && [ $SECONDS -lt 50 ]; do piece "$1" "$2" "$3" || exit 1; shift 3; done' x "${todo[@]}" || exit 1
  left=(); for ((k = 0; k < ${#todo[@]}; k += 3)); do [ -s "${todo[k + 2]}" ] || left+=("${todo[@]:k:3}"); done; todo=("${left[@]}"); echo "$((${#todo[@]} / 3)) pieces to go"; done
[ "$DRAW" ] && exit      # DRAW=1: the pieces only
[ "$out/music.wav" -nt "$film/music.py" ] || $SLOT $PY "$film/music.py" "$out/music.wav" || exit 1
to=$out/rough_cut.mp4; [ $kind = final ] && to=$out/walkthrough.mp4; tags="-map_metadata -1 -metadata title=instant -movflags +faststart"
ffmpeg -v error -y -f concat -safe 0 -i "$out/$kind.txt" -i "$out/music.wav" -map 0:v -map 1:a -c:v copy -c:a aac -b:a 320k $tags "$to" || exit 1
if [ $kind = final ]; then      # the one for git: 80 MB, whatever the length; the poster: the title's valley with a mark to press
  V=$((80 * 8000 / at - 192)); (cd "$out" && for pass in 1 2; do $SLOT nice ffmpeg -v error -y -i "$to" -c:v libx264 -preset slow -profile:v high -level 4.2 -refs 4 -pix_fmt yuv420p -b:v ${V}k -maxrate $((V * 3))k -bufsize $((V * 4))k -pass $pass -passlogfile small $([ $pass = 1 ] && echo "-an -f null /dev/null" || echo "-c:a aac -b:a 192k -ac 2 $tags walkthrough_small.mp4") || exit 1; done; rm -f small-*) || exit 1
  ffmpeg -v error -y -ss ${POSTER:-170.5} -i "$to" -frames:v 1 "$out/poster.png" && $PY "$film/poster.py" "$out/poster.png" "$out/walkthrough.jpg"; fi
ls -la "$to"
$PY "$film/jumps.py" "$to"      # says where a picture does not belong between its neighbours
