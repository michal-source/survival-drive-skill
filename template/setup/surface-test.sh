#!/bin/bash
# surface-test.sh DEVICE SERIAL — full-disk write+read test, then partition + format (run with sudo).
#
# ERASES THE WHOLE DISK. Asks you to type the device name, then hands the work to a background
# system job (survives SSH disconnect; ~5 h for 1 TB over USB 3):
#   1. badblocks: write a pattern to every sector, read it back (forces pending sectors to be
#      rewritten: the disk either recovers them or swaps in spares)
#   2. SMART again, verdict PASS/FAIL
#   3. partition + format as a survival drive (prep-drive.sh), whatever the verdict
#      (FAIL = use only for a minimal test setup; the verdict is stored on the drive)
# Progress:  journalctl -u sd-surface-test -f      Result: ~/.local/state/survival-drive/surface-test.json
set -euo pipefail
DEV=${1:?usage: surface-test.sh /dev/sdX SERIAL}; SERIAL=${2:?serial required}
HERE=$(dirname "$(readlink -f "$0")")
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
NAME=$(basename "$DEV")

if [ "${SD_STAGE:-}" != run ]; then
  [ "$(lsblk -dno SERIAL "$DEV" | tr -d ' ')" = "$SERIAL" ] || { echo "ABORT: serial mismatch"; exit 1; }
  [ "$(lsblk -dno TRAN "$DEV")" = usb ] || { echo "ABORT: not a USB disk"; exit 1; }
  if lsblk -nro MOUNTPOINTS "$DEV" | grep -q .; then echo "ABORT: something on $DEV is mounted"; exit 1; fi
  lsblk -o NAME,SIZE,MODEL,SERIAL,FSTYPE,LABEL "$DEV"
  echo; echo "This ERASES everything on $DEV, tests every sector (~5 h), then formats it."
  read -r -p "Type  $NAME  to erase it (anything else cancels): " ans
  [ "$ans" = "$NAME" ] || { echo "cancelled"; exit 1; }
  systemctl reset-failed sd-surface-test 2>/dev/null || true
  systemd-run --unit=sd-surface-test --description="Survival drive surface test $DEV" \
    --setenv=SD_STAGE=run --setenv=SD_USER="${SUDO_USER:?run with sudo from your normal user}" --nice=10 -p IOSchedulingClass=best-effort "$HERE/surface-test.sh" "$DEV" "$SERIAL"
  echo "Started in the background. You can close this window."
  echo "Progress: journalctl -u sd-surface-test -f"
  exit 0
fi

# ---------- background stage (systemd-run) ----------
# smartctl exit codes are bit flags; judge output, not exit codes
set +e +o pipefail
OUT=$(getent passwd "$SD_USER" | cut -d: -f6)/.local/state/survival-drive/surface-test.json
SM="smartctl -d sat"; $SM -i "$DEV" >/dev/null 2>&1 || SM="smartctl"
attr() { $SM -A "$DEV" | awk -v a="$1" '$2==a {print $10+0; f=1} END {if(!f) print -1}'; }
snap() { echo "\"realloc\": $(attr Reallocated_Sector_Ct), \"pending\": $(attr Current_Pending_Sector), \"uncorrectable\": $(attr Offline_Uncorrectable), \"hours\": $(attr Power_On_Hours)"; }
write() { printf '{"device": "%s", "serial": "%s", "stage": "%s", "updated": "%s", %s}\n' "$DEV" "$SERIAL" "$1" "$(date -Is)" "$2" > "$OUT"; chown "$SD_USER:" "$OUT"; }

BEFORE=$(snap)
write "badblocks running" "\"before\": {$BEFORE}"
echo "SMART before: $BEFORE"
badblocks -wsv -t 0 -b 4096 -o /tmp/sd-badblocks.txt "$DEV" 2>&1 | tr '\b' '\n' | grep -v '^\s*$' | awk 'NR%200==1 || /done|Pass|bad blocks/'
NBAD=$(wc -l < /tmp/sd-badblocks.txt)
AFTER=$(snap)
echo "SMART after: $AFTER   badblocks found: $NBAD"
P=$(attr Current_Pending_Sector); U=$(attr Offline_Uncorrectable); R=$(attr Reallocated_Sector_Ct)
if [ "$NBAD" -eq 0 ] && [ "$P" -le 0 ] && [ "$U" -le 0 ] && [ "$R" -le 8 ]; then V=PASS; else V=FAIL; fi
echo "VERDICT: $V"
write "formatting" "\"verdict\": \"$V\", \"bad_blocks\": $NBAD, \"before\": {$BEFORE}, \"after\": {$AFTER}"

if ! PREP_CONFIRMED="$NAME" PREP_SKIP_HEALTH=1 "$HERE/prep-drive.sh" "$DEV" "$SERIAL"; then
  write "format failed" "\"verdict\": \"$V\", \"bad_blocks\": $NBAD, \"before\": {$BEFORE}, \"after\": {$AFTER}"
  echo "Formatting FAILED"; exit 1
fi
write "done" "\"verdict\": \"$V\", \"bad_blocks\": $NBAD, \"before\": {$BEFORE}, \"after\": {$AFTER}"
echo "Finished: verdict $V, drive formatted."
