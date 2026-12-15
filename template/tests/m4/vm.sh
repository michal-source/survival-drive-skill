#!/bin/bash
# vm.sh MODE OSDISK [DATADISK] [--mem MB] [--name N] [--net] [--no-display]   MODE: uefi-sb | uefi | bios
# Headless QEMU/KVM boot of a test disk. Serial console -> socket $W/<name>.sock (tests/m4/vmsh.py), log $W/<name>.serial, QMP socket -> $W/<name>.qmp,
# screenshots: tests/m4/shot.sh <name> FILE.png. No network device unless --net (T4.10 uses --net).
set -euo pipefail
MODE=$1; OS=$2; shift 2; DATA=""; MEM=4096; NAME=vm; NET=0; VGA=std
[ $# -gt 0 ] && [[ $1 != --* ]] && { DATA=$1; shift; }
while [ $# -gt 0 ]; do case $1 in --mem) MEM=$2; shift;; --name) NAME=$2; shift;; --net) NET=1;; --no-display) VGA=none;; esac; shift; done
W=${W:-$HOME/survival-drive-work/m4/vm}; mkdir -p "$W"; rm -f "$W/$NAME".{qmp,serial,pid,sock}
A=(-enable-kvm -cpu host -smp 2 -m "$MEM" -name "$NAME" -display none -vga "$VGA"
   -chardev "socket,id=s0,path=$W/$NAME.sock,server=on,wait=off,logfile=$W/$NAME.serial" -serial chardev:s0 -qmp "unix:$W/$NAME.qmp,server,nowait" -pidfile "$W/$NAME.pid" -daemonize
   -drive "file=$OS,format=raw,if=virtio,snapshot=on")
[ -n "$DATA" ] && A+=(-drive "file=$DATA,format=raw,if=virtio,snapshot=on")
[ $NET = 1 ] && A+=(-nic user,model=virtio-net-pci) || A+=(-nic none)
case $MODE in
  uefi-sb) cp /usr/share/OVMF/OVMF_VARS_4M.ms.fd "$W/$NAME.vars"
           A+=(-machine q35,smm=on -global driver=cfi.pflash01,property=secure,value=on
               -drive if=pflash,format=raw,unit=0,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.secboot.fd
               -drive "if=pflash,format=raw,unit=1,file=$W/$NAME.vars");;
  uefi)    cp /usr/share/OVMF/OVMF_VARS_4M.fd "$W/$NAME.vars"
           A+=(-machine q35 -drive if=pflash,format=raw,unit=0,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.fd
               -drive "if=pflash,format=raw,unit=1,file=$W/$NAME.vars");;
  bios)    A+=(-machine pc);;
  *) echo "mode: uefi-sb | uefi | bios"; exit 2;;
esac
qemu-system-x86_64 "${A[@]}"
echo "started $NAME ($MODE, ${MEM} MB) pid $(cat "$W/$NAME.pid")"
