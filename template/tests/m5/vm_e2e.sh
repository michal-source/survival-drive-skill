#!/bin/bash
# vm_e2e.sh WORKDIR DRIVE   (rootless, KVM)   The whole chain the way someone uses it, in one fresh Ubuntu VM:
#   1. start the menu from a survival drive (start.sh, nothing installed)
#   2. menu "Copy this drive", for someone else, onto an empty exFAT disk
#   3. start the menu from that copy
#   4. on the copy's menu, "Set up an updating computer"
# The source drive is made-up content plus, from the real DRIVE, builder/, bin/linux-x86_64/, start.sh and the
# search and 0.8B models (as manifest items, so the copy carries them). Buttons are pressed through the page's own
# web calls (tests/m5/menu_client.py). A test-only polkit rule stands in for the password dialog; everything else is
# the real path. Internet in the VM: apt packages and Python packages only (programs and models come from the drive).
set -uo pipefail
R=$(cd "$(dirname "$0")/../.." && pwd); W=$(readlink -f "${1:?WORKDIR}"); DRV=$(readlink -f "${2:?DRIVE}")
PY=$R/vendor/pyenv/bin/python; PORT=2231; cd "$W"
ok=0; bad=0; check() { if eval "$2"; then echo "ok   $1"; ok=$((ok+1)); else echo "FAIL $1"; bad=$((bad+1)); fi; }
[ -f ubuntu-26.04-minimal-cloudimg-amd64.img ] || { echo "no base image in $W"; exit 2; }
E5=$(ls "$DRV"/models/multilingual-e5-small*.gguf | head -1); Q=$(ls "$DRV"/models/Qwen3.5-0.8B*.gguf | head -1)
[ -f "$E5" ] && [ -f "$Q" ] && [ -d "$DRV/bin/linux-x86_64" ] && [ -d "$DRV/builder/template" ] || { echo "the drive lacks e5, 0.8B, bin/linux-x86_64 or builder/"; exit 2; }
rm -f disk.qcow2 src.img dst.img seed.iso console.log qemu.pid
qemu-img create -q -f qcow2 -F qcow2 -b ubuntu-26.04-minimal-cloudimg-amd64.img disk.qcow2 20G
qemu-img create -q -f raw src.img 4G; qemu-img create -q -f raw dst.img 4G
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
  - mkfs.exfat -L NEWDRIVE /dev/vdc
  - mkdir -p /media/tester/SURVIVAL /media/tester/NEWDRIVE
  - mount -o uid=\$(id -u tester),gid=\$(id -g tester),fmask=0022,dmask=0022 /dev/vdb /media/tester/SURVIVAL
  - mount -o uid=\$(id -u tester),gid=\$(id -g tester),fmask=0022,dmask=0022 /dev/vdc /media/tester/NEWDRIVE
  - systemctl restart polkit || true
  - loginctl enable-linger tester
  - touch /run/vm-ready
E
xorriso -as mkisofs -quiet -o seed.iso -V cidata -J -r user-data meta-data 2>/dev/null
qemu-system-x86_64 -enable-kvm -cpu host -m 3072 -smp 2 -display none -daemonize -pidfile qemu.pid \
  -serial file:console.log -drive file=disk.qcow2,if=virtio -drive file=src.img,if=virtio,format=raw \
  -drive file=dst.img,if=virtio,format=raw \
  -drive file=seed.iso,media=cdrom -netdev user,id=n,hostfwd=tcp:127.0.0.1:$PORT-:22 -device virtio-net,netdev=n
QPID=$(cat qemu.pid)
trap 'kill $QPID 2>/dev/null' EXIT INT TERM
S() { ssh -i "$W/key" -p $PORT -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o ConnectTimeout=5 tester@127.0.0.1 "$@"; }
for i in $(seq 120); do S test -f /run/vm-ready 2>/dev/null && break; sleep 5; done
A=/media/tester/SURVIVAL; B=/media/tester/NEWDRIVE
check "VM up, both disks exFAT and mounted" 'S "findmnt -no FSTYPE $A; findmnt -no FSTYPE $B" | grep -c exfat | grep -qx 2'

# the source drive: made-up content + the real tools, programs and the two models as manifest items
rm -rf drive-src; "$PY" -c "import sys; sys.path.insert(0, '$R/tests/m5'); import drive_menu_demo as d; d.make_drive('drive-src')"
rm -f drive-src/models/m.gguf
"$PY" - drive-src "$E5" "$Q" <<'P'
import json, os, sys
s, e5, q = sys.argv[1:]
m = json.load(open(f"{s}/manifest.json")); m["items"].pop("qwen-2b", None)
items = {i["id"]: i for i in json.load(open(os.path.expanduser("~/survival-drive/config/items.json")))["items"]}
for iid, f in (("multilingual-e5-small", e5), ("qwen3.5-0.8b", q)):
    it = items[iid]
    m["items"][iid] = {"name": it["name"], "kind": "model", "version": it["source"]["version"],
                       "file": "models/" + os.path.basename(f), "size": os.path.getsize(f), "sha256": it["source"]["sha256"],
                       "licence": it["licence"], "shareable": True, "category": "model", "index": "none",
                       "min_age_days": 3650, "installed": "2026-12-01T00:00:00+01:00"}
json.dump(m, open(f"{s}/manifest.json", "w"), indent=1)
P
"$R/vendor/kiwix/kiwix-manage" drive-src/zim/library.xml add drive-src/zim/*.zim
tar -C drive-src -cf - . | S "tar -C $A -xf - 2>/dev/null"
tar -C "$DRV" -cf - builder bin/linux-x86_64 bin/sources start.sh start.bat start.command START-HERE.txt \
  "models/$(basename "$E5")" "models/$(basename "$Q")" | S "tar -C $A -xf - 2>/dev/null"
S "mkdir -p $A/manuals/own && echo mine > $A/manuals/own/notes.txt"     # a private folder: must stay out of a copy to give away
scp -q -i key -P $PORT -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null "$R/tests/m5/menu_client.py" tester@127.0.0.1:
MC="python3 ~/menu_client.py"
start() { S "cd ~; setsid nohup sh $1/start.sh --no-browser > ~/launch-$2.log 2>&1 < /dev/null & echo started" >/dev/null; }
ready() { for i in $(seq 100); do S "$MC drives" >/dev/null 2>&1 && return 0; sleep 5; done; return 1; }
stop() { S "pkill -TERM -f '[b]uilder/template/drive/launch.py'"; for i in $(seq 20); do S "pgrep -f 'kiwix-serve|llama-server|server.py'" >/dev/null || return 0; sleep 2; done; }

echo "== 1. start from the drive"
start $A a; ready; R1=$?
check "menu runs from the drive" '[ $R1 = 0 ]' || S "tail -15 ~/launch-a.log"
S "$MC drives" > drives.txt
check "the empty disk is offered, the drive itself is not" "grep -q '^DRIVE $B refused: None' drives.txt && ! grep -q '^DRIVE $A' drives.txt" || cat drives.txt

echo "== 2. copy this drive, for someone else"
S "$MC copy $B --shareable" > copy.txt 2>&1; RC=$?
check "copy job finished and checked itself" '[ $RC = 0 ] && grep -q "^JOB copy done" copy.txt' || tail -15 copy.txt
check "copy has the content and both models" 'S "test -f $B/zim/a_2026-01.zim && test -f $B/models/$(basename "$E5") && test -f $B/models/$(basename "$Q")"'
check "copy leaves out the restricted item, house manual and own/" 'S "test ! -e $B/zim/b_2026-01.zim && test ! -e $B/manuals/home && test ! -e $B/manuals/own"'
check "copy carries start files, programs and tools" 'S "test -f $B/start.sh && test -f $B/start.bat && test -x $B/bin/linux-x86_64/llama/llama-server && test -f $B/builder/template/setup/updating-machine.sh"'
check "copy carries the programs' source code" 'S "test -f $B/bin/sources/SOURCES.txt && ls $B/bin/sources | grep -q ^kiwix-tools && ls $B/bin/sources | grep -q ^gcc-16"'
check "copy is marked as a copy, to give away" 'S "python3 -c \"import json; m=json.load(open(\\\"$B/.survival-drive.json\\\")); print(bool(m.get(\\\"clone_of\\\")), m.get(\\\"shareable\\\"))\"" | grep -qx "True True"'
stop

echo "== 3. start from the copy"
start $B b; ready; R3=$?
check "menu runs from the copy" '[ $R3 = 0 ]' || S "tail -15 ~/launch-b.log"
check "the copy's library and models run" 'S "grep -q \"ready: kiwix\" ~/launch-b.log && grep -q \"ready: embed\" ~/launch-b.log && grep -q \"ready: llm\" ~/launch-b.log"'
check "the copy's menu uses the copy's own tools" 'S "pgrep -af server.py" | grep -q "$B/builder/template/app/server.py"'

echo "== 4. on the copy: set up an updating computer"
S "$MC updater" > updater.txt 2>&1; RC=$?
check "setup finished (all 6 steps)" '[ $RC = 0 ] && grep -q "^JOB updater done" updater.txt' || tail -20 updater.txt
S "cat ~/.local/state/survival-drive/ui/job.log" > updater-full.log      # the whole job log (the menu shows the last lines)
check "programs and search model taken from the drive, not downloaded" 'grep -q "llama: z disku" updater-full.log && grep -q "kiwix: z disku" updater-full.log && grep -q "e5: z disku" updater-full.log'
check "worker, downloader and timers running (incl. weekly check)" '[ "$(S "systemctl --user is-active sd-aria2 sd-worker sd-worker-cpu sd-ratecap.timer sd-summary.timer sd-check.timer" | grep -cx active)" = 6 ]'
check "weekly check skips quietly with the drive unplugged" 'S "~/survival-drive/tools/update.sh --data /nonexistent --check --if-plugged" | grep -q "not plugged in"'
check "the copy names this VM as its updater" 'S "python3 -c \"import json;print(json.load(open(\\\"$B/.survival-drive.json\\\"))[\\\"updater\\\"][\\\"host\\\"])\"" | grep -qx newpc'
check "the drive folder is remembered (local.conf)" 'S "grep -qx DATA_DIR=$B ~/.config/survival-drive/local.conf"'
check "first update check wrote its report for the copy" 'S "grep -q $B ~/.local/state/survival-drive/pending-updates.json"'
check "the menu now sees this VM as the updating computer" 'S "$MC state" | grep -q "\"this_is_updater\": true"'
check "the original drive was not touched by the setup" '! S "grep -q updater $A/.survival-drive.json"'
stop
echo "$ok passed, $bad failed"; [ $bad = 0 ]
