#!/bin/bash
# make-test-image.sh BUILD_DIR OUT.img [--os-gb 12] [--append "sd.debug sd.text"] [--timeout 1]
# Rootless: builds a GPT disk image laid out like the real drive's boot side (spec §3):
#   p1 BIOS boot 1M | p2 ESP 512M (signed shim + GRUB) | p3 SURVIVAL_OS ext4 (live/current, grub.cfg, tools)
# The data partition is a separate disk in tests (the M1 exFAT test image, label SURVIVAL).
set -euo pipefail
R=$(cd "$(dirname "$0")/.." && pwd)
B=$1; OUT=$2; shift 2; OSGB=12; APPEND=""; TMO=""
while [ $# -gt 0 ]; do case $1 in --os-gb) OSGB=$2; shift;; --append) APPEND=$2; shift;; --timeout) TMO=$2; shift;; esac; shift; done
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
ESP_MB=512; OS_MB=$((OSGB*1024)); TOTAL_MB=$((1 + 1 + ESP_MB + OS_MB + 1))
# --- SURVIVAL_OS contents
mkdir -p "$T/os/live/current" "$T/os/boot/grub" "$T/os/persist" "$T/os/tools/memtest86+"
cp "$B"/{vmlinuz,initrd,filesystem.squashfs,version.txt,sha256} "$T/os/live/current/"
cp "$B"/memtest/* "$T/os/tools/memtest86+/" 2>/dev/null || true
sed -e "s#^set args=\"\(.*\)\"#set args=\"\1 $APPEND\"#" ${TMO:+-e "s#^set timeout=.*#set timeout=$TMO#"} \
  "$R/image/grub/grub.cfg" > "$T/os/boot/grub/grub.cfg"
cp -r /usr/lib/grub/i386-pc "$T/os/boot/grub/"            # BIOS modules (grub.cfg insmods)
mkfs.ext4 -q -F -L SURVIVAL_OS -E root_owner=0:0 -d "$T/os" "$T/os.img" ${OS_MB}M
# --- ESP: signed shim + signed GRUB in the removable path, tiny config that finds SURVIVAL_OS
mkfs.vfat -n SD_EFI -C "$T/esp.img" $((ESP_MB*1024)) >/dev/null
M="mmd -i $T/esp.img"; C="mcopy -i $T/esp.img"
$M ::/EFI ::/EFI/BOOT ::/EFI/ubuntu
$C /usr/lib/shim/shimx64.efi.signed.latest ::/EFI/BOOT/BOOTX64.EFI
$C /usr/lib/grub/x86_64-efi-signed/grubx64.efi.signed ::/EFI/BOOT/grubx64.efi
$C /usr/lib/shim/mmx64.efi ::/EFI/BOOT/mmx64.efi
$C "$R/image/grub/early.cfg" ::/EFI/BOOT/grub.cfg
$C "$R/image/grub/early.cfg" ::/EFI/ubuntu/grub.cfg
# --- disk: GPT + partitions
rm -f "$OUT"; truncate -s ${TOTAL_MB}M "$OUT"
sgdisk -a 2048 -n 1:2048:+1M -t 1:EF02 -c 1:"BIOS boot" \
          -n 2:0:+${ESP_MB}M -t 2:EF00 -c 2:"EFI system" \
          -n 3:0:+${OS_MB}M -t 3:8300 -c 3:SURVIVAL_OS "$OUT" >/dev/null
start() { sgdisk -i "$1" "$OUT" | awk '/First sector/{print $3}'; }
dd if="$T/esp.img" of="$OUT" bs=512 seek=$(start 2) conv=notrunc,sparse status=none
dd if="$T/os.img"  of="$OUT" bs=512 seek=$(start 3) conv=notrunc,sparse status=none
# --- legacy BIOS: GRUB core in the BIOS boot partition, finds SURVIVAL_OS by label
grub-mkimage -O i386-pc -o "$T/core.img" -c "$R/image/grub/early.cfg" -p /boot/grub \
  biosdisk part_gpt ext2 search search_label normal configfile linux linux16 echo test serial terminal
# what grub-bios-setup does, without root: boot.img code into the MBR (partition table kept),
# core.img into the BIOS boot partition, and the two sector pointers patched in
python3 - "$OUT" /usr/lib/grub/i386-pc/boot.img "$T/core.img" "$(start 1)" <<'PY'
import struct, sys
out, bootimg, coreimg, lba = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
boot = bytearray(open(bootimg, "rb").read()); core = bytearray(open(coreimg, "rb").read())
n = (len(core) + 511) // 512; core += bytes(n * 512 - len(core))
assert n <= 2048, "core.img larger than the 1 MiB BIOS boot partition"
struct.pack_into("<Q", boot, 0x5c, lba)                  # GRUB_BOOT_MACHINE_KERNEL_SECTOR
struct.pack_into("<QHH", core, 0x200 - 12, lba + 1, n - 1, 0x820)   # diskboot blocklist: rest of core
with open(out, "r+b") as f:
    f.seek(0); mbr = bytearray(f.read(512)); mbr[:440] = boot[:440]; f.seek(0); f.write(mbr)
    f.seek(lba * 512); f.write(core)
print(f"BIOS boot: core.img {n} sectors at LBA {lba}")
PY
echo "test disk: $OUT ($(du -h "$OUT" | cut -f1) used of ${TOTAL_MB} MB), image $(cat "$B/version.txt")"
