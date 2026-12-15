#!/bin/bash
# shot.sh NAME OUT.png [key ...]  — optional keys (QEMU sendkey names) are sent first, then a screenshot.
#   a key argument "t:some text" types that text (US layout).
set -eu
W=${W:-$HOME/survival-drive-work/m4/vm}; N=$1; OUT=$2; shift 2
q() { python3 - "$W/$N.qmp" "$1" <<'PY'
import socket, sys, time
s=socket.socket(socket.AF_UNIX); s.connect(sys.argv[1]); s.recv(4096)
for m in ('{"execute":"qmp_capabilities"}', sys.argv[2]):
    s.sendall(m.encode()+b"\n"); time.sleep(0.2); s.recv(65536)
PY
}
keys() { for a in "$@"; do if [[ $a == t:* ]]; then python3 -c '
import sys
m={" ":"spc","-":"minus","=":"equal","/":"slash",".":"dot",",":"comma",";":"semicolon","'"'"'":"apostrophe","\\":"backslash","[":"bracket_left","]":"bracket_right","`":"grave_accent"}
sh={"_":"minus","+":"equal","?":"slash",">":"dot","<":"comma",":":"semicolon","\"":"apostrophe","|":"backslash","{":"bracket_left","}":"bracket_right","~":"grave_accent","!":"1","@":"2","#":"3","$":"4","%":"5","^":"6","&":"7","*":"8","(":"9",")":"0"}
for c in sys.argv[1]:
    if c in m: print(m[c])
    elif c in sh: print("shift-"+sh[c])
    elif c.isupper(): print("shift-"+c.lower())
    else: print(c)' "${a#t:}"; else echo "$a"; fi; done; }
for k in $(keys "$@"); do q "{\"execute\":\"human-monitor-command\",\"arguments\":{\"command-line\":\"sendkey $k\"}}"; sleep 0.08; done
q "{\"execute\":\"screendump\",\"arguments\":{\"filename\":\"$W/$N.ppm\"}}"; sleep 0.5
python3 - "$W/$N.ppm" "$OUT" <<'PY'
import sys, zlib, struct
d=open(sys.argv[1],'rb').read(); p=d.split(b'\n',3); w,h=map(int,p[1].split()); px=p[3]
raw=b''.join(b'\x00'+px[y*w*3:(y+1)*w*3] for y in range(h))
c=lambda t,b: struct.pack('>I',len(b))+t+b+struct.pack('>I',zlib.crc32(t+b))
open(sys.argv[2],'wb').write(b'\x89PNG\r\n\x1a\n'+c(b'IHDR',struct.pack('>IIBBBBB',w,h,8,2,0,0,0))+c(b'IDAT',zlib.compress(raw,6))+c(b'IEND',b''))
PY
echo "$OUT"
