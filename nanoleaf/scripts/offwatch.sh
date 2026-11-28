#!/bin/bash
# Turn a controller off via the API, time how long until it turns itself back on, repeat.
# Usage: scripts/offwatch.sh A1CF [cycles] [max-wait-seconds]   -> appends to logs/offwatch.log
cd "$(dirname "$0")/.." || exit 1
. ./tokens.env
d=$1; v="TOKEN_$d"; base="http://Elements-$d.local:16021/api/v1/${!v}"
isOn() { curl -s -m 4 "$base/state/on" | grep -q true; }
for i in $(seq 1 "${2:-5}"); do
  curl -s -m 4 -X PUT -d '{"on":{"value":false}}' "$base/state"
  t0=$SECONDS; off=$(date +%T); res="still off after ${3:-600}s"
  while [ $((SECONDS-t0)) -lt "${3:-600}" ]; do
    sleep 2; isOn && res="back on after $((SECONDS-t0))s" && break
  done
  echo "$(date +%F) $d off@$off -> $res (at $(date +%T))" | tee -a logs/offwatch.log
  sleep 5
done
