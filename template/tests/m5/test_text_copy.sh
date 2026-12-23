#!/bin/bash
# test_text_copy.sh: text mode's "Copy this drive" (image/overlay/usr/local/bin/sd-copy) against the made-up drive of
# tests/m5/drive_menu_demo.py, with tests/m5/fake_dialog.py answering the questions. No real drive touched.
set -u
R=$(cd "$(dirname "$0")/../.." && pwd); PY=${PY:-$R/vendor/pyenv/bin/python}; T=$(mktemp -d); P=$((20000 + RANDOM % 20000))
mkdir -p "$T/new-drive2" "$T/fakebin"; echo hi > "$T/new-drive2/photo.jpg"
"$PY" "$R/tests/m5/drive_menu_demo.py" "$T" --port $P >"$T/server.log" 2>&1 & S=$!
trap 'kill $S 2>/dev/null; rm -rf "${T:?}"' EXIT
for i in $(seq 60); do curl -sf -o /dev/null http://127.0.0.1:$P/api/drive/state && break; sleep 1; done
printf '#!/bin/sh\nexec "%s" "%s" "$@"\n' "$PY" "$R/tests/m5/fake_dialog.py" > "$T/fakebin/dialog"; chmod +x "$T/fakebin/dialog"
ok=0; bad=0; check() { if eval "$2"; then echo "ok   $1"; ok=$((ok+1)); else echo "FAIL $1"; bad=$((bad+1)); fi; }
A=$T/answers
run() { PATH="$T/fakebin:$PATH" SD_APP=http://127.0.0.1:$P DIALOG_ANSWERS=$A timeout 300 "$PY" "$R/image/overlay/usr/local/bin/sd-copy"; }
# pick new-drive2, a copy to give away, yes, then eject
printf '0 =new-drive2  \n0 =to give away\n0\n0\n0\n' > "$A"
run; rc=$?
check "sd-copy finished" '[ $rc = 0 ]' || tail -20 "$A.log"
check "it asked which drive, what to copy, to confirm, and offered eject" 'grep -q "Kam kopírovat" "$A.log" && grep -q "Co kopírovat" "$A.log" && grep -q "Kopírovat .* na disk new-drive2" "$A.log" && grep -q "hotová a zkontrolovaná" "$A.log"'
check "progress was shown while copying" 'grep -q -- "--infobox" "$A.log"'
check "copy there, to give away: personal item and house manual left out, photo kept" '[ -f "$T/new-drive2/zim/a_2026-01.zim" ] && [ ! -e "$T/new-drive2/zim/b_2026-01.zim" ] && [ ! -e "$T/new-drive2/manuals/home" ] && [ -f "$T/new-drive2/photo.jpg" ]'
check "the confirmation listed what is left out" 'grep -q "left out" "$A.log"'
check "every answer was used" '[ ! -s "$A" ]'
# a drive that refuses (FAT32-like reasons are shown in the list, choosing it explains instead of copying)
: > "$A.log"; printf '1\n' > "$A"
run; rc=$?
check "Back leaves without doing anything" '[ $rc = 0 ] && ! grep -q "Co kopírovat" "$A.log"'
echo "$ok passed, $bad failed"; [ $bad = 0 ]
