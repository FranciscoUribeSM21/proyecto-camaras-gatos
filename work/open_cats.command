#!/bin/zsh
set -eu
cd -- "${0:A:h}"
if [[ ! -x ../.venv/bin/python ]]; then
    print -u2 'Crea el entorno .venv siguiendo el README del proyecto.'
    exit 1
fi
exec ../.venv/bin/python yoosee_player.py
