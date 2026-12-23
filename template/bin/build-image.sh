#!/bin/bash
# build-image.sh [--out DIR] [--suite resolute]
# Builds the live OS (spec §4) without root: mmdebstrap --mode=unshare -> tar -> squashfs.
# Output DIR/<version>/: filesystem.squashfs vmlinuz initrd version.txt packages.list sha256 build.log
set -euo pipefail
R=$(cd "$(dirname "$0")/.." && pwd)
OUT=${OUT:-$HOME/survival-drive-work/m4/build}; SUITE=resolute
while [ $# -gt 0 ]; do case $1 in --out) OUT=$2; shift;; --suite) SUITE=$2; shift;; esac; shift; done
VER=$(date +%Y.%m.%d-%H%M)-$(git -C "$R" rev-parse --short HEAD 2>/dev/null || echo dev)
D=$OUT/$VER; mkdir -p "$D"; exec > >(tee "$D/build.log") 2>&1
export SOURCE_DATE_EPOCH=$(git -C "$R" log -1 --format=%ct 2>/dev/null || date +%s)
# the chroot is built in TMPDIR: must be on disk (/tmp is RAM) and reachable by the mapped uid (not $HOME)
export TMPDIR=${SD_BUILD_TMP:-/var/tmp}
# apt runs as a mapped (sub)uid that cannot read $HOME: stage the Mozilla key world-readable
KEYDIR=$(mktemp -d /tmp/sd-build-keys.XXXX); chmod 755 "$KEYDIR"; install -m 644 "$R/image/keys/mozilla.asc" "$KEYDIR/"
trap 'rm -rf "$KEYDIR"' EXIT
(cd "$R/image/overlay" && find . -mindepth 1) > "$KEYDIR/overlay.list"; chmod 644 "$KEYDIR/overlay.list"
PKGS=$(grep -vE '^\s*(#|$)' "$R/image/packages.txt" | tr '\n' ',' | sed 's/,$//')
M=http://archive.ubuntu.com/ubuntu
echo "== build $VER ($SUITE), $(grep -cvE '^\s*(#|$)' "$R/image/packages.txt") packages"
nice -n 10 mmdebstrap --mode=unshare --variant=apt --format=tar \
  --components=main,restricted,universe,multiverse \
  --include="$PKGS" \
  --aptopt='APT::Install-Recommends "false"' \
  --aptopt='Acquire::http::Dl-Limit "2400"' --aptopt='Acquire::https::Dl-Limit "2400"' \
  --setup-hook='mkdir -p "$1/etc/apt/preferences.d"' \
  --setup-hook='printf "Package: *\nPin: origin packages.mozilla.org\nPin-Priority: 100\n\nPackage: firefox-esr*\nPin: origin packages.mozilla.org\nPin-Priority: 1000\n" > "$1/etc/apt/preferences.d/mozilla"' \
  --customize-hook="sync-in $R/image/overlay /" \
  --customize-hook="while read -r p; do chown -h 0:0 \"\$1/\$p\"; [ -L \"\$1/\$p\" ] || chmod go-w \"\$1/\$p\"; done < $KEYDIR/overlay.list" \
  --customize-hook='mkdir -p "$1/etc/apt/keyrings"' \
  --customize-hook="copy-in $KEYDIR/mozilla.asc /etc/apt/keyrings/" \
  --customize-hook="grep -rl 'signed-by=$KEYDIR' \"\$1/etc/apt/\" | xargs -r sed -i 's#signed-by=$KEYDIR/#signed-by=/etc/apt/keyrings/#'" \
  --customize-hook="echo $VER > \"\$1/etc/sd-image-version\"" \
  --customize-hook='chroot "$1" systemctl enable sd-settings.service sd-boot.service nftables.service NetworkManager.service' \
  --customize-hook='printf "\nif [ \"\$(tty)\" = /dev/tty1 ] && [ -z \"\${SD_SESSION:-}\" ]; then exec /usr/local/bin/sd-kiosk; fi\n" >> "$1/etc/skel/.profile"' \
  --customize-hook='chroot "$1" locale-gen cs_CZ.UTF-8 en_US.UTF-8 && chroot "$1" update-locale LANG=cs_CZ.UTF-8' \
  --customize-hook='S=/usr/share/initramfs-tools/scripts/casper-bottom/41apt_build_cache_cdrom; chroot "$1" dpkg-divert --quiet --local --rename --add $S && printf "#!/bin/sh\ncase \$1 in prereqs) exit 0;; esac\nexit 0\n" > "$1$S" && chmod 755 "$1$S"' \
  --customize-hook='chroot "$1" systemctl enable sd-debug-console.service' \
  --customize-hook='chroot "$1" update-initramfs -u -k all' \
  --customize-hook='chroot "$1" dpkg-query -W -f="\${Package} \${Version}\n" > "$1/tmp/packages.list"' \
  --customize-hook="copy-out /tmp/packages.list $D/" \
  --customize-hook="sync-out /boot $D/boot" \
  --customize-hook='rm -f "$1/tmp/packages.list" "$1/etc/machine-id" "$1/var/lib/dbus/machine-id"; touch "$1/etc/machine-id"; rm -rf "$1/var/cache/apt/archives/"*.deb "$1/var/lib/apt/lists/"*_Packages' \
  "$SUITE" "$D/rootfs.tar" \
  "deb $M $SUITE main restricted universe multiverse" \
  "deb $M $SUITE-updates main restricted universe multiverse" \
  "deb http://security.ubuntu.com/ubuntu $SUITE-security main restricted universe multiverse" \
  "deb [signed-by=$KEYDIR/mozilla.asc] https://packages.mozilla.org/apt mozilla main"
echo "== squashfs"
nice -n 10 sqfstar -comp zstd -Xcompression-level 15 -quiet "$D/filesystem.squashfs" < "$D/rootfs.tar"
rm -f "$D/rootfs.tar"
K=$(ls "$D"/boot/vmlinuz-* | sort -V | tail -1); I=$(ls "$D"/boot/initrd.img-* | sort -V | tail -1)
cp "$K" "$D/vmlinuz"; cp "$I" "$D/initrd"
mkdir -p "$D/memtest"; cp "$D"/boot/mt86+x64 "$D/memtest/"
rm -rf "$D/boot"
echo "$VER" > "$D/version.txt"
(cd "$D" && sha256sum filesystem.squashfs vmlinuz initrd version.txt > sha256)
du -sh "$D"/filesystem.squashfs "$D"/initrd; echo "== done: $D"
