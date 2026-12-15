#!/bin/bash
# prep-drive.sh DEVICE SERIAL — health-check, partition and format a survival drive (run with sudo).
#
# ERASES THE WHOLE DISK. Refuses unless DEVICE has exactly SERIAL, is USB, and is not mounted.
# Layout (spec §3): 1 MB BIOS boot | 512 MB ESP (FAT32) | 20 GB SURVIVAL_OS (ext4) | rest SURVIVAL_DATA (exFAT)
# Boot code and the live OS are added later (M4, setup-drive.sh); this only makes the partitions.
# Aborts before writing anything if SMART shows a failing disk.
set -euo pipefail
DEV=${1:?usage: prep-drive.sh /dev/sdX SERIAL}; SERIAL=${2:?serial required}
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
[ -b "$DEV" ] || { echo "$DEV is not a block device"; exit 1; }
NAME=$(basename "$DEV")

got_serial=$(lsblk -dno SERIAL "$DEV" | tr -d ' ')
tran=$(lsblk -dno TRAN "$DEV")
[ "$got_serial" = "$SERIAL" ] || { echo "ABORT: $DEV serial is '$got_serial', expected '$SERIAL'"; exit 1; }
[ "$tran" = usb ] || { echo "ABORT: $DEV is not a USB disk ($tran)"; exit 1; }
if lsblk -nro MOUNTPOINTS "$DEV" | grep -q .; then echo "ABORT: something on $DEV is mounted"; exit 1; fi
if findmnt -no SOURCE / | grep -q "$NAME"; then echo "ABORT: $DEV holds the system"; exit 1; fi

echo "== Disk"
lsblk -o NAME,SIZE,MODEL,SERIAL,FSTYPE,LABEL "$DEV"

echo; echo "== 1/4 Health check (SMART)"
# smartctl exit codes are bit flags (non-zero even for harmless log entries): judge the output instead
set +e +o pipefail
command -v smartctl >/dev/null || apt-get install -y -qq smartmontools >/dev/null
SM="smartctl -d sat"
$SM -i "$DEV" >/dev/null 2>&1 || SM="smartctl"
if [ "${PREP_SKIP_HEALTH:-}" = 1 ]; then
  echo "   skipped (surface test already ran)"
else
$SM -H "$DEV" | grep -iE "result|status" || true
$SM -A "$DEV" | awk '$2 ~ /Reallocated_Sector_Ct|Current_Pending_Sector|Offline_Uncorrectable|Power_On_Hours|Reallocated_Event_Count|UDMA_CRC_Error_Count/ {printf "   %-26s %s\n", $2, $10}'
bad=$($SM -A "$DEV" | awk '$2 ~ /Reallocated_Sector_Ct|Current_Pending_Sector|Offline_Uncorrectable/ {s+=$10} END {print s+0}')
if ! $SM -H "$DEV" | grep -qiE "PASSED|OK"; then echo "ABORT: SMART overall health is not PASSED"; exit 1; fi
if [ "$bad" -gt 0 ]; then echo "ABORT: $bad bad/pending sectors. Don't trust this disk with the survival drive."; exit 1; fi
echo "   running 2-minute short self-test…"
$SM -t short "$DEV" >/dev/null
sleep 130
$SM -l selftest "$DEV" | sed -n '/Num/,/^$/p' | head -3
if $SM -l selftest "$DEV" | sed -n '/# 1/p' | grep -qv "Completed without error"; then
  echo "ABORT: short self-test did not complete without error"; exit 1; fi
fi

set -e -o pipefail
echo; echo "This ERASES everything on $DEV ($(lsblk -dno SIZE,MODEL "$DEV" | xargs), serial $SERIAL)."
if [ -n "${PREP_CONFIRMED:-}" ]; then ans=$PREP_CONFIRMED; else
  read -r -p "Type  $NAME  to erase it (anything else cancels): " ans; fi
[ "$ans" = "$NAME" ] || { echo "cancelled"; exit 1; }

echo; echo "== 2/4 Partitioning (GPT)"
wipefs -a -q "$DEV"
sgdisk --zap-all "$DEV" >/dev/null
sgdisk -n1:2048:+1M -t1:EF02 -c1:"BIOS boot" \
       -n2:0:+512M  -t2:EF00 -c2:"EFI system" \
       -n3:0:+20G   -t3:8300 -c3:SURVIVAL_OS \
       -n4:0:0      -t4:0700 -c4:SURVIVAL_DATA "$DEV" >/dev/null
partprobe "$DEV"; udevadm settle
P="$DEV"; [[ "$NAME" =~ [0-9]$ ]] && P="${DEV}p"

echo "== 3/4 Formatting"
mkfs.vfat -F 32 -n SD_EFI "${P}2" >/dev/null
mkfs.ext4 -q -L SURVIVAL_OS "${P}3"
mkfs.exfat -L SURVIVAL "${P}4" >/dev/null   # exFAT labels max 11 chars; found by PARTLABEL
udevadm settle
# OS partition owned by the user so builds/rotation (M4) don't need sudo
tmp=$(mktemp -d); mount "${P}3" "$tmp"; chown "${SUDO_USER:-${SD_USER:-root}}:" "$tmp"; umount "$tmp"; rmdir "$tmp"

if [ "${PREP_SKIP_HEALTH:-}" != 1 ]; then
  echo "== 4/4 Long self-test started (runs inside the disk, ~2.5 h; the disk stays usable)"
  { $SM -t long "$DEV" | grep -i "test will complete"; } || true
fi

echo; lsblk -o NAME,SIZE,FSTYPE,LABEL,PARTLABEL "$DEV"
ls /mnt/SURVIVAL_DATA >/dev/null 2>&1 && findmnt /mnt/SURVIVAL_DATA -no SOURCE,FSTYPE,OPTIONS | cut -c1-120
echo "Done. The drive mounts by itself at /mnt/SURVIVAL_DATA and /mnt/SURVIVAL_OS."
