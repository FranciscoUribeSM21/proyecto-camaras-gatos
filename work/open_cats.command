#!/bin/zsh
set -eu
cd -- "${0:A:h}"
exec /Applications/calibre.app/Contents/MacOS/calibre-debug -e "$PWD/yoosee_player.py" 2>/dev/null
