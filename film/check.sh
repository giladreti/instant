#!/bin/bash
# What to look at after a cut: check.sh FILM.mp4 FOLDER writes sheet_*.jpg (two pictures a second), joins_*.jpg (each scene change, a tenth of a second between pictures), and prints pictures that do not belong between their neighbours (jumps.py), loudness
f=$1; o=$2; mkdir -p "$o"; ffmpeg -v error -y -i "$f" -vf "fps=2,scale=384:-1,tile=8x8" "$o/sheet_%d.jpg"
i=0; for s in 6 16 26 38 52 58 70 86 88 100 110 116 120.3 145.5 156 168; do ffmpeg -v error -y -ss "$(echo "$s - .6" | bc)" -t 1.2 -i "$f" -vf "fps=10,scale=320:-1,tile=12x1" -frames:v 1 "$o/join_$(printf %02d $i).png"; i=$((i + 1)); done
for k in 0 1; do ffmpeg -v error -y -start_number $((k * 8)) -i "$o/join_%02d.png" -vf "tile=1x8" -frames:v 1 "$o/joins_$k.jpg"; done; rm "$o"/join_??.png
${PY:-python3} "$(dirname "$(realpath "$0")")/jumps.py" "$f"
ffmpeg -i "$f" -af ebur128=peak=true -vn -f null - 2>&1 | grep -E "I:|LRA:|Peak:" | tail -3
