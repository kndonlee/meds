#!/bin/bash
# Poll both controllers for an auth token. Hold a controller's power button
# 5-7s (LEDs flash) to open its 30s pairing window; this catches it.
# Tokens are written to tokens.env (git-ignored). Usage: scripts/pair.sh [seconds]
cd "$(dirname "$0")/.." || exit 1
touch tokens.env
end=$((SECONDS + ${1:-600}))
while [ $SECONDS -lt $end ]; do
  missing=0
  for d in A1CF CB22; do
    grep -q "^TOKEN_$d=" tokens.env && continue
    missing=1
    r=$(curl -s -m 3 -X POST "http://Elements-$d.local:16021/api/v1/new")
    t=$(printf '%s' "$r" | sed -n 's/.*"auth_token" *: *"\([^"]*\)".*/\1/p')
    [ -n "$t" ] && echo "TOKEN_$d=$t" >> tokens.env && echo "$(date +%T) paired $d"
  done
  [ $missing = 0 ] && echo "both paired" && exit 0
  sleep 2
done
echo "timed out; have: $(cut -d= -f1 tokens.env | tr '\n' ' ')"
