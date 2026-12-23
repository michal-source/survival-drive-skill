#!/bin/bash
# vm_launcher.sh WORKDIR DRIVE   (rootless, KVM)
# The Linux start file on a fresh Ubuntu that has nothing of ours installed (no numpy, no kiwix, no llama):
# a small exFAT drive gets made-up content plus, from the real DRIVE, builder/, bin/linux-x86_64/, start.sh,
# the search model and the 0.8B model. start.sh must bring up the menu and all services from the drive alone,
# stop everything when stopped, and also work when the drive is mounted noexec (programs copied to temp).
# WORKDIR must hold ubuntu-26.04-minimal-cloudimg-amd64.img. No internet is needed in the VM after boot.
set -uo pipefail
R=$(cd "$(dirname "$0")/../.." && pwd); W=$(readlink -f "${1:?WORKDIR}"); DRV=$(readlink -f "${2:?DRIVE}")
PY=$R/vendor/pyenv/bin/python; PORT=2230; cd "$W"
ok=0; bad=0; check() { if eval "$2"; then echo "ok   $1"; ok=$((ok+1)); else echo "FAIL $1"; bad=$((bad+1)); fi; }
[ -f ubuntu-26.04-minimal-cloudimg-amd64.img ] || { echo "no base image in $W"; exit 2; }
E5=$(ls "$DRV"/models/multilingual-e5-small*.gguf | head -1); Q=$(ls "$DRV"/models/Qwen3.5-0.8B*.gguf | head -1)
[ -f "$E5" ] && [ -f "$Q" ] && [ -d "$DRV/bin/linux-x86_64" ] || { echo "the drive lacks e5, 0.8B or bin/linux-x86_64"; exit 2; }
rm -f disk.qcow2 drive.img seed.iso console.log qemu.pid
qemu-img create -q -f qcow2 -F qcow2 -b ubuntu-26.04-minimal-cloudimg-amd64.img disk.qcow2 12G
qemu-img create -q -f raw drive.img 4G
[ -f key ] || ssh-keygen -q -t ed25519 -N "" -C vm-test -f key
cat > meta-data <<E
instance-id: sd-vm-$(date +%s)
local-hostname: otherpc
E
cat > user-data <<E
#cloud-config
users:
  - name: tester
    shell: /bin/bash
    lock_passwd: true
    sudo: "ALL=(ALL) NOPASSWD: /usr/bin/mount, /usr/bin/umount"
    ssh_authorized_keys: ["$(cat key.pub)"]
package_update: true
packages: [exfatprogs]
runcmd:
  - mkfs.exfat -L SURVIVAL /dev/vdb
  - mkdir -p /media/tester/SURVIVAL
  - mount -o uid=\$(id -u tester),gid=\$(id -g tester),fmask=0022,dmask=0022 /dev/vdb /media/tester/SURVIVAL
  - touch /run/vm-ready
E
xorriso -as mkisofs -quiet -o seed.iso -V cidata -J -r user-data meta-data 2>/dev/null
qemu-system-x86_64 -enable-kvm -cpu host -m 3072 -smp 2 -display none -daemonize -pidfile qemu.pid \
  -serial file:console.log -drive file=disk.qcow2,if=virtio -drive file=drive.img,if=virtio,format=raw \
  -drive file=seed.iso,media=cdrom -netdev user,id=n,hostfwd=tcp:127.0.0.1:$PORT-:22 -device virtio-net,netdev=n
trap 'kill $(cat "$W/qemu.pid" 2>/dev/null) 2>/dev/null' EXIT
S() { ssh -i "$W/key" -p $PORT -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o ConnectTimeout=5 tester@127.0.0.1 "$@"; }
for i in $(seq 120); do S test -f /run/vm-ready 2>/dev/null && break; sleep 5; done
M=/media/tester/SURVIVAL
check "VM up, drive exFAT mounted" 'S "findmnt -no FSTYPE $M" | grep -q exfat'
check "nothing of ours on the VM (no numpy, no kiwix, no llama)" '! S "python3 -c \"import numpy\" 2>/dev/null; command -v kiwix-serve llama-server"'

rm -rf drive-src; "$PY" -c "import sys; sys.path.insert(0, '$R/tests/m5'); import drive_menu_demo as d; d.make_drive('drive-src')"
rm -f drive-src/models/m.gguf
"$R/vendor/kiwix/kiwix-manage" drive-src/zim/library.xml add drive-src/zim/*.zim
{ tar -C drive-src -cf - .; } | S "tar -C $M -xf - 2>/dev/null"
tar -C "$DRV" -cf - builder bin/linux-x86_64 start.sh "models/$(basename "$E5")" "models/$(basename "$Q")" | S "tar -C $M -xf - 2>/dev/null"

U="python3 -c \"import sys,urllib.request; print(urllib.request.urlopen(sys.argv[1], timeout=600).status)\""
start() { S "cd ~; setsid nohup sh $M/start.sh --no-browser > ~/launch.log 2>&1 < /dev/null & echo started"; }   # no &&: the background job must be the launcher alone, or ssh waits for it
ready() { for i in $(seq 100); do S "$U http://127.0.0.1:8080/" 2>/dev/null | grep -qx 200 && return 0; sleep 5; done; return 1; }
stop() { S "pkill -TERM -f '[b]uilder/template/drive/launch.py'"; sleep 8; }

echo "== start from the drive"
start; ready; R1=$?
S "cat ~/launch.log" > launch1.log
check "menu answers on 127.0.0.1:8080" '[ $R1 = 0 ]' || tail -20 launch1.log
check "menu has the four choices" 'S "python3 -c \"import urllib.request as u; print(u.urlopen(\\\"http://127.0.0.1:8080/\\\").read().decode())\"" | grep -c "class=\"tile\"" | grep -qx 4'
check "library (kiwix-serve) runs from the drive" 'S "$U http://127.0.0.1:8081/" | grep -qx 200'
check "search model runs" 'S "$U http://127.0.0.1:8083/health" | grep -qx 200'
check "AI model runs (0.8B on 3 GB)" 'S "$U http://127.0.0.1:8082/health" | grep -qx 200 && grep -q "Qwen3.5-0.8B" launch1.log'
check "a question gets an answer page" 'S "$U \"http://127.0.0.1:8080/ask?q=How+do+I+purify+water\"" | grep -qx 200'
check "programs ran straight from the drive" '! grep -q "copying them" launch1.log'
check "a second start only opens the menu" 'S "sh $M/start.sh --no-browser" | grep -q "Already running"'
stop
check "stopping stops all services" '! S "pgrep -f \"kiwix-serve|llama-server|server.py\""'

echo "== drive mounted noexec"
S "sudo umount $M && sudo mount -o uid=\$(id -u),gid=\$(id -g),noexec /dev/vdb $M"
start; ready; R2=$?
S "cat ~/launch.log" > launch2.log
check "noexec drive: programs copied to temp, menu answers" '[ $R2 = 0 ] && grep -q "copying them" launch2.log' || tail -20 launch2.log
stop
check "nothing installed in the home folder" '! S "test -e ~/survival-drive || test -e ~/.local/share/survival-drive"'
echo "$ok passed, $bad failed"; [ $bad = 0 ]
