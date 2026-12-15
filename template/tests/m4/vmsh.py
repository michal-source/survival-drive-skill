#!/usr/bin/env python3
"""vmsh.py NAME 'command' [--timeout S] [--wait-boot S]
Runs a shell command on the VM's serial root console (boot option sd.debug) and prints its output.
Exit status = the command's exit status."""
import argparse, os, re, socket, sys, time, uuid
ap = argparse.ArgumentParser(); ap.add_argument("name"); ap.add_argument("cmd")
ap.add_argument("--timeout", type=float, default=120); ap.add_argument("--wait-boot", type=float, default=0)
a = ap.parse_args()
W = os.environ.get("W", os.path.expanduser("~/survival-drive-work/m4/vm"))
s = socket.socket(socket.AF_UNIX); s.connect(f"{W}/{a.name}.sock"); s.settimeout(1)
def read_until(pat, limit):
    buf, end = b"", time.time() + limit
    while time.time() < end:
        try:
            d = s.recv(65536)
            if d: buf += d
        except socket.timeout:
            pass
        m = re.search(pat, buf)
        if m: return buf, m
    return buf, None
# get a prompt: poke until the root shell answers
tag = uuid.uuid4().hex[:8]; end = time.time() + max(a.wait_boot, 15)
while True:
    s.sendall(f"\recho RDY\"\"{tag}\r".encode())      # quotes: the echoed input never matches
    _, m = read_until(rb"RDY" + tag.encode(), 5)
    if m: break
    if time.time() > end: sys.exit("no root shell on the serial console (booted with sd.debug?)")
s.sendall(f"stty -echo cols 200; export PAGER=cat SYSTEMD_PAGER=cat TERM=dumb; ({a.cmd}) 2>&1; echo \"EN\"\"D{tag} $?\"\r".encode())
buf, m = read_until(rb"END" + tag.encode() + rb" (\d+)", a.timeout)
out = buf[:m.start()] if m else buf
out = re.sub(rb"\x1b\][^\x07\x1b]*(\x07|\x1b\\)|\x1b\[[0-9;?]*[A-Za-z]", b"", out).replace(b"\r", b"")
lines = out.decode(errors="replace").split("\n")
lines = [re.sub(r"^root@[^#]*# ?", "", l) for l in lines]
print("\n".join(l for l in lines if tag not in l and "stty -echo" not in l).strip())
sys.exit(int(m.group(1)) if m else 124)
