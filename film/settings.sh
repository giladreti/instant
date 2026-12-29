# Where the film finds and keeps things. Your own places go into settings.local.sh beside this file (not in git), or into the environment.
here=$(dirname "$(realpath "${BASH_SOURCE[0]}")"); [ -f "$here/settings.local.sh" ] && . "$here/settings.local.sh"
export FILM_CLIPS=${FILM_CLIPS:-$HOME/Pictures/Insta360}      # the folder of the clips; only read
export FILM_DATA=${FILM_DATA:-$here/data}                                           # all that is made from them, about 4 GB, 9 for the final film
export FILM_OUT=${FILM_OUT:-$FILM_DATA/out} FILM_THREE=${FILM_THREE:-$FILM_DATA/three} FILM_FONTS=${FILM_FONTS:-/usr/share/fonts/opentype/inter} FILM_PORT=${FILM_PORT:-8179}
export PY=${PY:-python} PYTHONPATH=${PYTHONPATH:-$(realpath "$here/../src")}         # a python with instant's needs, `track` among them
export SLOT INSTANT_SDK                                                             # a command that heavy work is run through; the MediaSDK's folder, for one still with the AI stitch
