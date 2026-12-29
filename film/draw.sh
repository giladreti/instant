#!/bin/bash
# draw.sh ID "QUERY": one headless Chrome of our own draws what the query asks for, and is stopped when the page says DONE or ERR.
#   still=NAME:SECONDS,NAME:SECONDS   pictures as PNG         from=N&to=M   frames N to M-1 as JPEG, 00000.jpg ...
# serve.py must be running. T: seconds to wait at most.
out=${FILM_OUT:-$(dirname "$(realpath "$0")")/out}; log=$out/log_$1; rm -f "$log"
setsid google-chrome --headless=new --user-data-dir="$out/profile_$1" --no-first-run --disable-extensions --disable-background-networking --use-angle=gl-egl --ignore-gpu-blocklist \
  --enable-gpu --window-size=1920,1080 "http://127.0.0.1:${FILM_PORT:-8179}/page/film.html?id=$1&$2" > /dev/null 2>&1 &
p=$!
for _ in $(seq $((${T:-100} * 4))); do grep -qE "^(DONE|ERR )" "$log" 2> /dev/null && break; sleep .25; done
kill -- -$p 2> /dev/null; cat "$log"; grep -q "^DONE" "$log"
