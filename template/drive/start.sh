#!/bin/bash
# Survival Drive launcher (Linux; the live OS runs it as: start.sh --live).
# Starts, all on 127.0.0.1 only: kiwix-serve (8081), embedding server (8083), tier 0 model (8082),
# librarian app (8080). Whatever can't start is skipped; the app falls back (word search, no-AI mode).
# bin/linux-x86_64/llama/ must include libgomp.so.1 next to llama-server (RUNPATH $ORIGIN), so it runs on any distro.
set -u
D=$(cd "$(dirname "$0")" && pwd); B=$D/bin/linux-x86_64; LOG=${XDG_RUNTIME_DIR:-/tmp}/survival-drive; mkdir -p "$LOG"
LIVE=0; [ "${1:-}" = --live ] && LIVE=1
pids=(); declare -A PID; trap 'kill "${pids[@]}" 2>/dev/null' EXIT INT TERM
run() { local n=$1; shift; "$@" >"$LOG/$n.log" 2>&1 & pids+=($!); PID[$n]=$!; echo "started $n"; }
PY=$(command -v python3 || true)
[ -n "$PY" ] && "$PY" -c "import numpy" 2>/dev/null || { echo "python3 with numpy is needed (the live OS has it)"; }
run kiwix "$B/kiwix/kiwix-serve" --address=127.0.0.1 --port=8081 --monitorLibrary --library "$D/zim/library.xml"
EMB=$(ls "$D"/models/multilingual-e5-small*.gguf 2>/dev/null | head -1)
[ -n "$EMB" ] && run embed "$B/llama/llama-server" -m "$EMB" --embedding --pooling mean -t 2 -tb 2 -np 1 \
  -c 512 -b 512 -ub 512 --host 127.0.0.1 --port 8083
# tier 0 model: hwcheck.py (M3) will choose; until then: 2B if >= 3 GB free memory, else 0.8B, else none
FREE=$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo)
M=""; if [ "$FREE" -ge 3000 ]; then M=$(ls "$D"/models/*qwen3.5-2b*.gguf "$D"/models/Qwen3.5-2B*.gguf 2>/dev/null | head -1); fi
[ -z "$M" ] && [ "$FREE" -ge 1500 ] && M=$(ls "$D"/models/*qwen3.5-0.8b*.gguf "$D"/models/Qwen3.5-0.8B*.gguf 2>/dev/null | head -1)
if [ -n "$M" ]; then
  run llm "$B/llama/llama-server" -m "$M" -c 4096 -t "$(nproc)" -np 1 --host 127.0.0.1 --port 8082
  echo "model: $(basename "$M") (free memory ${FREE} MB)" > "$LOG/model.txt"
else echo "no model: ${FREE} MB free memory" > "$LOG/model.txt"; fi
# wait (up to 2 min each) for what was started: kiwix answers on /, llama-server on /health once the model is loaded
up() { curl -sf -m 2 -o /dev/null "$1"; }
waitfor() {  # NAME URL: stop early if the process died
  for i in $(seq 120); do up "$2" && { echo "ready: $1"; return 0; }
    kill -0 "${PID[$1]}" 2>/dev/null || { echo "FAILED: $1 stopped, see $LOG/$1.log:"; tail -3 "$LOG/$1.log"; return 1; }
    sleep 1; done; echo "not ready after 2 min: $1"; return 1; }
waitfor kiwix http://127.0.0.1:8081/
[ -n "$EMB" ] && waitfor embed http://127.0.0.1:8083/health
[ -n "$M" ] && waitfor llm http://127.0.0.1:8082/health
run app "$PY" "$D/app/server.py" --data "$D" --port 8080 --kiwix http://127.0.0.1:8081 \
  --llm http://127.0.0.1:8082 --emb http://127.0.0.1:8083 --topics "$D/index/topics.json"
[ $LIVE = 0 ] && command -v xdg-open >/dev/null && { sleep 2; xdg-open http://127.0.0.1:8080/ >/dev/null 2>&1 & }
wait -n; echo "a service stopped; stopping all"
