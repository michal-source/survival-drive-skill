#!/bin/bash
# test_drive_menu.sh: the start menu and the /copy /updater pages' API on a made-up drive (tests/m5/drive_menu_demo.py). No real drive touched.
set -u
R=$(cd "$(dirname "$0")/../.." && pwd); PY=${PY:-$R/vendor/pyenv/bin/python}; T=$(mktemp -d); P=$((20000 + RANDOM % 20000))
mkdir -p "$T/new-drive2"; echo hi > "$T/new-drive2/photo.jpg"
"$PY" "$R/tests/m5/drive_menu_demo.py" "$T" --port $P >"$T/server.log" 2>&1 & S=$!
trap 'kill $S 2>/dev/null; rm -rf "$T"' EXIT
U=http://127.0.0.1:$P
for i in $(seq 60); do curl -sf -o /dev/null $U/api/drive/state && break; sleep 1; done
ok=0; bad=0; check() { if eval "$2"; then echo "ok   $1"; ok=$((ok+1)); else echo "FAIL $1"; bad=$((bad+1)); fi; }
TOKEN=$(curl -s $U/copy | grep -o 'const TOKEN="[^"]*"' | cut -d'"' -f2)
post() { curl -s -X POST -H "Content-Type: application/json" -H "X-SD-Token: $TOKEN" -d "$2" "$U$1"; }
m=$(curl -s $U/)
check "start menu has the four choices" '[[ $m == *"/search"* ]] && [[ $m == *"/updates"* ]] && [[ $m == *"/copy"* ]] && [[ $m == *"/updater"* ]]'
check "each choice page opens" '( for p in search updates copy updater; do [ "$(curl -s -o /dev/null -w %{http_code} $U/$p)" = 200 ] || exit 1; done )'
st=$(curl -s $U/api/drive/state)
check "both test drives offered" '[[ $st == *"/new-drive\""* ]] && [[ $st == *"/new-drive2\""* ]]'
check "no token: refused" '[ "$(curl -s -o /dev/null -w %{http_code} -X POST -d "{}" $U/api/drive/stop)" = 403 ]'
check "wrong token: refused" '[ "$(curl -s -o /dev/null -w %{http_code} -X POST -H "X-SD-Token: x" -d "{}" $U/api/drive/stop)" = 403 ]'
check "foreign host name: refused" '[ "$(curl -s -o /dev/null -w %{http_code} -H "Host: evil.example:$P" $U/copy)" = 403 ]'
check "a folder not offered can't be a target" '[[ $(post /api/drive/copy "{\"target\":\"/tmp\",\"profile\":null}") == *"error"* ]]'
o=$(curl -s "$U/api/drive/options?target=$T/new-drive2")
check "sizes: shareable leaves out the personal-licence item" '[[ $o == *"b_2026-01.zim"* ]]'
r=$(post /api/drive/copy "{\"target\":\"$T/new-drive2\",\"shareable\":true,\"profile\":null}")
check "copy starts" '[ "$r" = "{}" ]' || echo "$r"
for i in $(seq 60); do j=$(curl -s $U/api/drive/state); [[ $j == *'"state": "running"'* ]] || break; sleep 1; done
check "copy done and checked" '[[ $j == *"\"kind\": \"copy\""* ]] && [[ $j == *"\"state\": \"done\""* ]]' || echo "$j" | head -c 2000
check "photo kept, shareable content there, personal not" '[ -f "$T/new-drive2/photo.jpg" ] && [ -f "$T/new-drive2/zim/a_2026-01.zim" ] && [ ! -e "$T/new-drive2/zim/b_2026-01.zim" ] && [ ! -e "$T/new-drive2/manuals/home" ]'
r=$(post /api/drive/approve '{"ids":["anything"]}')
check "approve refuses ids not in the update report" '[[ $r == *"error"* ]]'
st=$(curl -s $U/api/drive/state)
check "state carries the fill sizes and downloads" '[[ $st == *"\"plans\""* ]] && [[ $st == *"\"downloads\""* ]]'
check "fill without worked-out sizes: refused" '[[ $(post /api/drive/fill "{\"profile\":\"lite\"}") == *"error"* ]]'
check "retry of a download that isn't failed: refused" '[[ $(post /api/drive/retry "{\"id\":\"0001-x\"}") == *"error"* ]]'
check "updates page has the fill and downloads parts" '[[ $(curl -s $U/updates) == *"fillbox"* ]] && [[ $(curl -s $U/updates) == *"dlbox"* ]]'
check "binder link in the menu; /binder answers" '[[ $m == *"/binder"* ]] && [ "$(curl -s -o /dev/null -w %{http_code} $U/binder)" = 200 ]'
g=$(curl -s $U/gaps)
check "what-it-lacks page: topic areas and known limits" '[[ $g == *"What the library lacks"* ]] && [[ $g == *"Known limits"* ]] && [[ $g == *"<h3>"* ]]'
echo "$ok passed, $bad failed"; [ $bad = 0 ]
