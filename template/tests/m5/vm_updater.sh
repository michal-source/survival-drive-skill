#!/bin/bash
# vm_updater.sh WORKDIR BUILDER_DIR   (spec T5.7, rootless, KVM)
# A fresh Ubuntu VM becomes the updating computer using only the drive's own builder/ (plus internet):
# a small exFAT "survival drive" (made-up content + BUILDER_DIR as builder/) is attached as a second disk,
# then builder/template/setup/updating-machine.sh runs in the VM exactly as the Disk menu runs it.
# WORKDIR must hold ubuntu-26.04-minimal-cloudimg-amd64.img. The VM has no desktop, so a test-only polkit
# rule lets pkexec through without the password dialog; everything else is the real path.
# To keep the internet use small, llama.cpp, kiwix-tools and the embedding model are copied in from this
# machine (their download step is skipped because they exist); apt and pip download for real.
set -uo pipefail
R=$(cd "$(dirname "$0")/../.." && pwd); W=$(readlink -f "${1:?WORKDIR}"); BLD=$(readlink -f "${2:?BUILDER_DIR}")
PY=$R/vendor/pyenv/bin/python; PORT=2229; cd "$W"
ok=0; bad=0; check() { if eval "$2"; then echo "ok   $1"; ok=$((ok+1)); else echo "FAIL $1"; bad=$((bad+1)); fi; }
[ -f ubuntu-26.04-minimal-cloudimg-amd64.img ] || { echo "no base image in $W"; exit 2; }
rm -f disk.qcow2 drive.img seed.iso console.log qemu.pid
qemu-img create -q -f qcow2 -F qcow2 -b ubuntu-26.04-minimal-cloudimg-amd64.img disk.qcow2 20G
qemu-img create -q -f raw drive.img 3G
[ -f key ] || ssh-keygen -q -t ed25519 -N "" -C vm-test -f key
cat > meta-data <<E
instance-id: sd-vm-$(date +%s)
local-hostname: newpc
E
cat > user-data <<E
#cloud-config
users:
  - name: tester
    shell: /bin/bash
    lock_passwd: true
    ssh_authorized_keys: ["$(cat key.pub)"]
package_update: true
packages: [pkexec, polkitd, exfatprogs]
write_files:
  - path: /etc/polkit-1/rules.d/49-vm-test.rules
    content: |
      // test VM only: no desktop here, so no password dialog; lets the test user through pkexec
      polkit.addRule(function(action, subject) { if (subject.user == "tester") return polkit.Result.YES; });
runcmd:
  - mkfs.exfat -L SURVIVAL /dev/vdb
  - mkdir -p /media/tester/SURVIVAL
  - mount -o uid=\$(id -u tester),gid=\$(id -g tester) /dev/vdb /media/tester/SURVIVAL
  - systemctl restart polkit || true
  - touch /run/vm-ready
E
xorriso -as mkisofs -quiet -o seed.iso -V cidata -J -r user-data meta-data 2>/dev/null
qemu-system-x86_64 -enable-kvm -cpu host -m 2048 -smp 2 -display none -daemonize -pidfile qemu.pid \
  -serial file:console.log -drive file=disk.qcow2,if=virtio -drive file=drive.img,if=virtio,format=raw \
  -drive file=seed.iso,media=cdrom -netdev user,id=n,hostfwd=tcp:127.0.0.1:$PORT-:22 -device virtio-net,netdev=n
trap 'kill $(cat "$W/qemu.pid" 2>/dev/null) 2>/dev/null' EXIT
S() { ssh -i "$W/key" -p $PORT -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o ConnectTimeout=5 tester@127.0.0.1 "$@"; }
for i in $(seq 120); do S test -f /run/vm-ready 2>/dev/null && break; sleep 5; done
check "VM up, drive formatted exFAT and mounted" 'S "findmnt -no FSTYPE /media/tester/SURVIVAL" | grep -q exfat'

# the made-up drive + the real builder/
rm -rf drive-src; "$PY" -c "import sys; sys.path.insert(0, '$R/tests/m5'); import drive_menu_demo as d; d.make_drive('drive-src')"
cp -r "$BLD" drive-src/builder
tar -C drive-src -cf - . | S "tar -C /media/tester/SURVIVAL -xf - 2>/dev/null; ls /media/tester/SURVIVAL"
tar -C "$R/vendor" -cf - llama kiwix | S "mkdir -p ~/survival-drive/vendor && tar -C ~/survival-drive/vendor -xf -"
S "mkdir -p ~/survival-drive-work/models" && cat ~/survival-drive-work/models/e5.gguf | S "cat > ~/survival-drive-work/models/e5.gguf"

echo "== running the setup from the drive"
S "bash /media/tester/SURVIVAL/builder/template/setup/updating-machine.sh /media/tester/SURVIVAL" > run.log 2>&1
grep -E "^(STEP|FAIL|DONE)" run.log
check "setup finished (DONE)" 'grep -q "^DONE" run.log' || tail -25 run.log
check "worker, downloader and timers running" 'S "systemctl --user is-active sd-aria2 sd-worker sd-worker-cpu sd-ratecap.timer sd-summary.timer" | grep -vq -x active; [ $? = 1 ]'
check "drive names this VM as its updater" 'S "python3 -c \"import json;print(json.load(open(\\\"/media/tester/SURVIVAL/.survival-drive.json\\\"))[\\\"updater\\\"][\\\"host\\\"])\"" | grep -qx newpc'
check "the drive folder is remembered (local.conf)" 'S "grep -x DATA_DIR=/media/tester/SURVIVAL ~/.config/survival-drive/local.conf" >/dev/null'
check "first update check wrote its report" 'S "grep -q /media/tester/SURVIVAL ~/.local/state/survival-drive/pending-updates.json"'
check "the Disk menu sees this VM as the updating computer" 'S "cd ~/survival-drive/app && ~/survival-drive/vendor/pyenv/bin/python -c \"import drivetools as d; print(d.updater_state(\\\"/media/tester/SURVIVAL\\\")[\\\"this_is_updater\\\"])\"" | grep -qx True'
check "the new PC can copy the drive (shareable, with builder/)" 'S "mkdir -p ~/copy && ~/survival-drive/vendor/pyenv/bin/python ~/survival-drive/bin/sd-clone ~/copy --from /media/tester/SURVIVAL --shareable >/dev/null && test -f ~/copy/builder/template/setup/updating-machine.sh && test ! -e ~/copy/zim/b_2026-01.zim"'

# another computer written on the drive: the setup must stop and say who
S "python3 - <<'P'
import json; p = '/media/tester/SURVIVAL/.survival-drive.json'; m = json.load(open(p))
m['updater'] = {'id': 'someoneelse', 'host': 'OtherPC', 'since': '2026-01-01'}; json.dump(m, open(p, 'w'))
P"
S "bash ~/survival-drive/setup/updating-machine.sh /media/tester/SURVIVAL" > run2.log 2>&1
check "refuses when another computer updates the drive" 'grep -q "^FAIL.*OtherPC" run2.log'
echo "$ok passed, $bad failed"; [ $bad = 0 ]
