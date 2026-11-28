#!/bin/bash
# Log every event from one controller with timestamps to logs/<DEV>.log.
# Usage: scripts/monitor.sh A1CF|CB22
# SSE event types: id 1 = state (attr 1 on, 2 brightness, 3 hue, 4 sat, 5 ct, 6 colorMode),
#                  id 2 = layout, id 3 = effects, id 4 = touch (gesture, panelId)
cd "$(dirname "$0")/.." || exit 1
. ./tokens.env
d=$1; v="TOKEN_$d"; t=${!v}
[ -z "$t" ] && echo "no token for $d" && exit 1
mkdir -p logs
base="http://Elements-$d.local:16021/api/v1/$t"
ts() { while IFS= read -r l; do l=${l%$'\r'}; [ -n "$l" ] && echo "$(date '+%F %T') $1 $l"; done; }
# 10s poll of on/brightness as a cross-check on the event stream
( while :; do curl -s -m 4 "$base/state" | python3 -c "
import json,sys
try:
    s=json.load(sys.stdin); print('on=%s bri=%s mode=%s'%(s['on']['value'],s['brightness']['value'],s['colorMode']))
except Exception as e: print('poll-fail',e)"; sleep 10; done | ts POLL >> "logs/$d.log" ) &
trap "kill $! 2>/dev/null" EXIT
while :; do
  curl -s -N -m 86400 "$base/events?id=1,2,3,4" | ts EVENT >> "logs/$d.log"
  echo "$(date '+%F %T') STREAM reconnect" >> "logs/$d.log"; sleep 2
done
