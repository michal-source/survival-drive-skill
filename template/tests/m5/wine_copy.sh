#!/bin/bash
# wine_copy.sh DRIVE   Copying on Windows, with the drive's own Windows programs (bin/windows-x86_64) under Wine.
# A made-up survival drive is Z:\...\src, an empty folder is drive E:. Checks the copy tool, the check tool and
# the copy page's backend (drive letters, the copy job, stop) as Windows runs them. Wine is not Windows: the real
# check is M7 on a Windows PC, but path handling, drive letters and the job runner are exercised here.
# Uses its own throwaway Wine prefix in a temp folder; the user's Wine setup is not touched.
# MADE_SRC=DIR: use a made-up drive built elsewhere (on a machine without libzim).
set -uo pipefail
R=$(cd "$(dirname "$0")/../.." && pwd); DRV=$(readlink -f "${1:?DRIVE}")
WB=$DRV/bin/windows-x86_64; [ -x "$WB/python/python.exe" ] || { echo "no bin/windows-x86_64 on $DRV"; exit 2; }
T=$(mktemp -d); trap 'WINEPREFIX=$T/wp "${WS:-wineserver}" -k 2>/dev/null; rm -rf "${T:?}"' EXIT
# no Mono/Gecko installers, no menu entries in the user's desktop; Wine needs a display to set up its prefix
export WINEPREFIX=$T/wp WINEDEBUG=-all WINEDLLOVERRIDES="mscoree,mshtml=;winemenubuilder.exe=d" PYTHONIOENCODING=utf-8
ok=0; bad=0; check() { if eval "$2"; then echo "ok   $1"; ok=$((ok+1)); else echo "FAIL $1"; bad=$((bad+1)); fi; }
if [ -n "${MADE_SRC:-}" ]; then cp -r "$MADE_SRC" "$T/src"     # made elsewhere (drive_menu_demo needs libzim)
else "$R/vendor/pyenv/bin/python" -c "import sys; sys.path.insert(0, '$R/tests/m5'); import drive_menu_demo as d; d.make_drive('$T/src')" >/dev/null 2>&1; fi
mkdir -p "$T/src/bin" "$T/target" && ln -s "$WB" "$T/src/bin/windows-x86_64"   # kiwix-manage.exe for library.xml
WS=$(command -v wineserver || echo /usr/lib/x86_64-linux-gnu/wine/wineserver)
wineboot -i >/dev/null 2>&1
ln -sfn "$T/target" "$WINEPREFIX/dosdevices/e:"   # after setup (a prefix made with it already there hangs)
"$WS" -k; "$WS" -w                                 # Wine reads drive letters when it starts: restart it
wine reg add 'HKCU\Software\Wine\WineDbg' /v ShowCrashDialog /t REG_DWORD /d 0 /f >/dev/null 2>&1   # no crash pop-ups
W() { wine "$WB/python/python.exe" "$@" 2>&1 | tr -d '\r'; }
ZS="Z:$(echo "$T/src" | tr / '\\')"
check "the drive's Windows Python runs" 'W -c "import sqlite3, json, ctypes; print(42)" | grep -qx 42'
# not checked: numpy. Wine 10 lacks ucrtbase crealf, so "import numpy" crashes under Wine (not on Windows);
# the copy tools and the copy page don't use numpy, only search does.
CLONE="Z:$(echo "$R/bin/sd-clone" | tr / '\\')"; VERIFY="Z:$(echo "$R/bin/sd-verify" | tr / '\\')"

echo "== copy tool"
out=$(W "Z:$(echo "$R/bin/sd-clone" | tr / '\\')" 'E:\' --from "$ZS" --shareable --alongside); echo "$out" > "$T/clone.log"
check "shareable copy to E: finishes" 'grep -q "^done: " "$T/clone.log"' || tail -15 "$T/clone.log"
check "content copied, personal-licence item and house manual left out" '[ -f "$T/target/zim/a_2026-01.zim" ] && [ ! -e "$T/target/zim/b_2026-01.zim" ] && [ ! -e "$T/target/manuals/home" ]'
check "library.xml written with the Windows kiwix-manage" 'grep -q "a_2026-01.zim" "$T/target/zim/library.xml" && ! grep -q "b_2026-01" "$T/target/zim/library.xml"'
check "state file uses / paths (same on every system)" 'grep -q "\"zim/a_2026-01.zim\"" "$T/target/.clone-state.json"'
check "nothing just copied was removed again" '! grep -q "removed old" "$T/clone.log"'
out2=$(W "Z:$(echo "$R/bin/sd-clone" | tr / '\\')" 'E:\' --from "$ZS" --shareable --alongside)
check "second run copies nothing" 'echo "$out2" | grep -q "of which 0.0 GB still to copy"'
check "check tool passes on E:" 'W "$VERIFY" --quick --data "E:\\" | grep -q "0 problem"'
ref=$(W "$CLONE" "$ZS\\zim" --from "$ZS")
check "refuses to copy into the source drive" 'echo "$ref" | grep -q "REFUSED"' || echo "$ref" | tail -4

echo "== copy page backend"
rm -rf "${T:?}/target"/* "${T:?}/target"/.[!.]*
cat > "$T/menu.py" <<'P'
import json, os, sys, time
sys.path.insert(0, sys.argv[1])
os.environ["SD_UI_DIR"] = sys.argv[3]
import drivetools as d
src = sys.argv[2]
ds, closed = d.drives(src)
e = [x for x in ds if x["path"].upper() == "E:\\"]
print("DRIVES", json.dumps([(x["path"], x["label"], x["fs"], x.get("refused")) for x in ds]))
print("E_OFFERED", bool(e) and not e[0].get("refused"))
print("SRC_NOT_OFFERED", not any(x["path"].upper().startswith("Z:") for x in ds))
m = d.Menu(src)
opts = m.options("E:\\")
print("OPTIONS", len(opts.get("options", [])), opts.get("error"))
r = m.post("/api/drive/copy", {"target": "E:\\", "profile": None, "shareable": True})
print("START", r)
for i in range(120):
    s = m.jobs.status()
    if s["state"] != "running":
        break
    time.sleep(1)
print("JOB", s["state"], s.get("step"))
print("LOG", "\n".join(s.get("log", [])[-6:]))
P
W "Z:$(echo "$T/menu.py" | tr / '\\')" "Z:$(echo "$R/app" | tr / '\\')" "$ZS" "Z:$(echo "$T/ui" | tr / '\\')" > "$T/menu.log"
check "E: is offered as a target, the source drive is not" 'grep -qx "E_OFFERED True" "$T/menu.log" && grep -qx "SRC_NOT_OFFERED True" "$T/menu.log"' || grep DRIVES "$T/menu.log"
check "sizes offered for E:" 'grep -qE "^OPTIONS [1-9]+ None" "$T/menu.log"'
check "copy job runs to the end, with the check step" 'grep -qx "JOB done kontrola kopie / checking the copy" "$T/menu.log"' || tail -12 "$T/menu.log"
check "the job copied onto E:" '[ -f "$T/target/zim/a_2026-01.zim" ] && [ -f "$T/target/manifest.json" ]'
echo "$ok passed, $bad failed"; [ $bad = 0 ]
