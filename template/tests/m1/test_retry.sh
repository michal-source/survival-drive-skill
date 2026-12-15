#!/bin/bash
# Automatic retries of the queue. Uses a temporary HOME, touches nothing real, needs no internet.
R=$(cd "$(dirname "$0")/../.." && pwd); export HOME=$(mktemp -d) SD_RETRY_S=2,2,2 SD_PAUSE_RETRY_S=2
mkdir -p "$HOME/survival-drive"; trap 'kill $W 2>/dev/null; rm -rf "$HOME"' EXIT; cd "$HOME"; bad=0
ok() { if [ "$2" = "$3" ]; then echo "ok    $1"; else echo "FAIL  $1: got '$2', expected '$3'"; bad=1; fi; }
st() { python3 -c "import json,glob;print(json.load(open(glob.glob('$HOME/.local/state/survival-drive/queue/*-$1.json')[0])).get('$2',''))"; }
add() { "$R/bin/sd" add "$@" >/dev/null; }
add flaky    -- bash -c 'echo x >> n1; [ $(wc -l < n1) -ge 3 ]' # fails twice, then works
add paused   -- bash -c 'echo x >> n2; [ $(wc -l < n2) -ge 2 ] || { echo "PAUSE: no connection"; exit 75; }'
add badsum   -- bash -c 'echo x >> n3; echo "CHECKSUM MISMATCH"; exit 1'
add --lane cpu hopeless -- bash -c 'echo x >> n4; exit 1'
add long     -- bash -c 'sleep 8; wc -l < n1 > seen'          # others must not wait for the whole queue
add last     -- bash -c 'wc -l < n1 > atlast'
"$R/bin/sd" worker & W="$!"; "$R/bin/sd" worker --lane cpu & W="$W $!"
for i in $(seq 90); do [ "$(st last state)$(st badsum state)$(st hopeless state)" = donefailedfailed ] && break; sleep 1; done
ok "fails twice, then works" "$(st flaky state)" done
ok "no connection: paused, then works" "$(st paused state)" done
ok "bad checksum: gives up after 3" "$(st badsum state) $(wc -l < survival-drive/n3)" "failed 3"
ok "index job: gives up after 3" "$(st hopeless state) $(wc -l < survival-drive/n4)" "failed 3"
exit $bad
