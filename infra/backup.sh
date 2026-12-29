#!/bin/sh
set -eu
umask 077
while true; do
  stamp=$(date -u +%Y%m%dT%H%M%SZ)
  target=/backups/$stamp.dump
  pg_dump -Fc -h db -U postgres quantflow > "$target.part"
  pg_restore --list "$target.part" >/dev/null
  mv "$target.part" "$target"
  sleep 86400
done
