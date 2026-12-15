#!/bin/bash
# "sd first" puts a queued job ahead; the others keep their order. Uses a temporary HOME, touches nothing real.
R=$(cd "$(dirname "$0")/../.." && pwd); export HOME=$(mktemp -d); mkdir -p "$HOME/survival-drive"; trap 'rm -rf "$HOME"' EXIT
for n in a b c; do "$R/bin/sd" add $n -- bash -c "echo $n >> $HOME/order" >/dev/null; done
"$R/bin/sd" first 0003-c; "$R/bin/sd" worker & W=$!
for i in $(seq 30); do [ "$(wc -l < "$HOME/order" 2>/dev/null || echo 0)" = 3 ] && break; sleep 1; done; kill $W; wait $W 2>/dev/null
got=$(tr -d '\n' < "$HOME/order"); [ "$got" = cab ] && echo "ok: $got" || { echo "FAIL: $got"; exit 1; }
