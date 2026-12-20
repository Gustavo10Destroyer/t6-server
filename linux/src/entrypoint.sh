#!/bin/sh
# Entrypoint do container T6: inicia o supervisor Python (tini é o PID 1).
set -eu

umask 022
unset DISPLAY WAYLAND_DISPLAY || true

exec python3 -u /opt/t6/t6-supervisor/__main__.py "$@"
