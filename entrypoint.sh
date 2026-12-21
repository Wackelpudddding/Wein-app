#!/bin/sh
# Legt Docker den Ordner "data" selbst an, gehört er root und die App dürfte nicht hineinschreiben.
# Deshalb als root starten, den Besitzer korrigieren und die App dann ohne root-Rechte ausführen.
set -e
if [ "$(id -u)" = "0" ]; then
    find "$DATA_DIR" ! -user wein -exec chown wein {} + || echo "Besitzer von $DATA_DIR nicht änderbar" >&2
    export HOME=/home/wein
    exec setpriv --reuid=wein --regid=wein --init-groups "$@"
fi
exec "$@"
