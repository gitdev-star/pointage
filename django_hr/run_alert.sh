#!/bin/bash
# Launched by cron (empty environment): reload the container environment
while IFS= read -r -d '' kv; do
  case "$kv" in
    *=*) export "$kv" ;;
  esac
done < /proc/1/environ
cd /app || exit 1
exec /usr/local/bin/python3 manage.py "$@"
