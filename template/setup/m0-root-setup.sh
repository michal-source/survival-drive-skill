#!/bin/bash
# Survival Drive — M0 one-time root setup of the build machine (Ubuntu).
# Run as:  sudo bash ~/survival-drive/setup/m0-root-setup.sh [--updater]
#   --updater: a computer that only keeps a drive updated (setup/updating-machine.sh runs this through pkexec):
#              fewer packages, no KVM group, and the user's session is not restarted.
# Safe to run again (idempotent). Touches no disk partitions.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "Run with sudo."; exit 1; }
U=${SUDO_USER:-$(id -nu "${PKEXEC_UID:-0}")}; [ "$U" != root ] || { echo "run with sudo (or pkexec) from your normal user"; exit 1; }
ID=$(id -u "$U"); GD=$(id -g "$U"); UPD=0; [ "${1:-}" = --updater ] && UPD=1

echo "== 1/5 Installing packages"
apt-get update -qq
if [ $UPD = 1 ]; then apt-get install -y aria2 exfatprogs python3-venv curl; else apt-get install -y \
  aria2 qemu-system-x86 qemu-utils ovmf \
  mmdebstrap uidmap squashfs-tools \
  mtools dosfstools exfatprogs gdisk \
  grub-pc-bin grub-efi-amd64-bin grub-efi-amd64-signed shim-signed \
  xorriso libarchive-tools python3-venv; fi

echo "== 2/5 Linger for $U (user services keep running without a login)"
loginctl enable-linger "$U"

echo "== 3/5 KVM access for $U (fast QEMU boot tests)"
[ $UPD = 1 ] && echo "   not needed here" || usermod -aG kvm "$U"

echo "== 4/5 Mount points for the survival drive (by label, only when plugged in)"
mkdir -p /mnt/SURVIVAL_DATA /mnt/SURVIVAL_OS
if ! grep -q 'LABEL=SURVIVAL_DATA' /etc/fstab; then
  cp -a /etc/fstab "/etc/fstab.bak-survival-$(date +%Y%m%d-%H%M%S)"
  cat >> /etc/fstab <<EOF
# Survival drive (added by survival-drive M0 setup). nofail = boot never waits for it.
PARTLABEL=SURVIVAL_DATA /mnt/SURVIVAL_DATA exfat nofail,x-systemd.automount,x-systemd.device-timeout=10s,uid=$ID,gid=$GD,fmask=0022,dmask=0022 0 0
LABEL=SURVIVAL_OS   /mnt/SURVIVAL_OS   ext4  nofail,x-systemd.automount,x-systemd.device-timeout=10s 0 0
EOF
  echo "   fstab entries added (backup kept next to /etc/fstab)."
else
  echo "   fstab entries already present."
fi
findmnt --verify --tab-file /etc/fstab >/dev/null && echo "   fstab verified OK."
systemctl daemon-reload

echo "== 5/5 Restarting $U's user manager so the kvm group applies to services"
[ $UPD = 1 ] && echo "   not needed here" || systemctl restart "user@$(id -u $U).service" || true

echo
echo "Done. Installed tool versions:"
for c in aria2c qemu-system-x86_64 mmdebstrap sgdisk mcopy xorriso; do
  printf '  %-20s %s\n' "$c" "$(command -v $c >/dev/null && ($c --version 2>&1 | head -1) || echo MISSING)"
done
echo "Linger: $(loginctl show-user $U -p Linger --value)"
echo "Groups: $(id -nG $U)"
