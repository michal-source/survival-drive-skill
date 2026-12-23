#!/usr/bin/env python3
"""fetch-programs.py [--data DIR] [--only SYSTEM ...]

Put the programs the launchers need on the drive: bin/<system>/{kiwix,llama,python} for every system in
config/programs.json (official builds, pinned). Downloads through aria2 (so the drive's rate cap covers them) into <data>/staging/programs/,
checks each file (publisher's checksum the first time, our recorded sha256 after that), unpacks into
bin/<system>.new and swaps it in. numpy is unpacked into that system's Python. bin/sources/ gets the source
code of the GPL/LGPL parts, which copies given away must carry ("--only sources" for just that). Files already
fetched with the right checksum are not downloaded again. Never touches anything else on the drive.
"""
import argparse, hashlib, json, os, shutil, subprocess, sys, tarfile, time, urllib.request, zipfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin"))
from sdlib import REPO, conf, marker, rpc, write_json  # noqa: E402

LOCK = os.path.join(REPO, "config", "programs.json")
UA = {"User-Agent": "survival-drive/1.0 (offline library; fetches pinned official program builds)"}


def get(url, dest):
    """Download through aria2, which holds the drive's overall rate cap."""
    if os.path.exists(dest):
        os.remove(dest)
    gid = rpc("aria2.addUri", [url], {"dir": os.path.dirname(dest), "out": os.path.basename(dest),
                                      "allow-overwrite": "true", "auto-file-renaming": "false"})
    while True:
        st = rpc("aria2.tellStatus", gid, ["status", "errorMessage"])
        if st["status"] == "complete":
            break
        if st["status"] in ("error", "removed"):
            sys.exit(f"download failed: {url}: {st.get('errorMessage', st['status'])}")
        time.sleep(2)
    try:
        rpc("aria2.removeDownloadResult", gid)
    except Exception:
        pass


def digest(path, algo):
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def resolve(e):
    """(url, file name, publisher check 'algo:hex')."""
    if e.get("pypi"):
        meta = json.load(urllib.request.urlopen(urllib.request.Request(f"https://pypi.org/pypi/{e['pypi']}/json", headers=UA), timeout=60))
        u = next(u for u in meta["urls"] if u["filename"] == e["file"])
        return u["url"], e["file"], "sha256:" + u["digests"]["sha256"]
    name = e.get("file") or urllib.request.unquote(e["url"].rsplit("/", 1)[1])
    if e["check"] == "tofu":
        return e["url"], name, None                     # no publisher checksum: only our recorded sha256
    if e["check"] == "md5-url":
        md5 = urllib.request.urlopen(urllib.request.Request(e["url"] + ".md5", headers=UA), timeout=60).read().decode().split()[0]
        return e["url"], name, "md5:" + md5
    return e["url"], name, e["check"]


def unpack(archive, into):
    """Unpack; a single top folder is dropped, so bin/<system>/<name>/ holds the program directly."""
    tmp = into + ".unpack"
    shutil.rmtree(tmp, ignore_errors=True); os.makedirs(tmp)
    if archive.endswith((".zip", ".whl")):
        with zipfile.ZipFile(archive) as z:
            for i in z.infolist():                      # keep the executable bit from zips made on Unix
                p = z.extract(i, tmp)
                mode = i.external_attr >> 16
                if mode & 0o111:
                    os.chmod(p, 0o755)
    else:
        with tarfile.open(archive) as t:
            t.extractall(tmp, filter="tar")
    top = os.listdir(tmp)
    src = os.path.join(tmp, top[0]) if len(top) == 1 and os.path.isdir(os.path.join(tmp, top[0])) else tmp
    shutil.rmtree(into, ignore_errors=True)
    shutil.move(src, into)
    shutil.rmtree(tmp, ignore_errors=True)


# Parts of Python and numpy the app never uses: thousands of small files that slow every copy of the drive.
TRIM = {"test", "tests", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3", "tcl", "include", "__pycache__",
        "terminfo"}


def trim(py):
    for d, dirs, _ in os.walk(py, topdown=True):
        for x in [x for x in dirs if x in TRIM or x.startswith(("tcl8", "tk8", "tcl9", "tk9"))]:
            shutil.rmtree(os.path.join(d, x)); dirs.remove(x)


def site_packages(py, system):
    if system.startswith("windows"):
        return os.path.join(py, "Lib", "site-packages")
    lib = os.path.join(py, "lib")
    return os.path.join(lib, next(n for n in os.listdir(lib) if n.startswith("python3")), "site-packages")


SOURCES_TXT = """Source code / Zdrojový kód

These archives are the source code of the free programs on this drive that are under the GNU GPL or LGPL,
in exactly the versions on it. Whoever gives this drive to others passes these on with it, as those licences
ask. Each line: file, licence, which program it belongs to.
Tyto archivy jsou zdrojový kód svobodných programů na tomto disku (licence GNU GPL/LGPL), přesně v těch
verzích, které na disku jsou. Kdo disk předá dál, předává s ním i je.

"""


def fetch_one(e, dest):
    """Download e to dest unless our pinned copy is already there; check it; record a first sha256."""
    url, fname, check = resolve(e)
    want = e.get("sha256")
    if not (os.path.exists(dest) and want and digest(dest, "sha256") == want):
        print(f"downloading {fname}", flush=True)
        get(url, dest)
    bad = want and digest(dest, "sha256") != want
    if check:
        algo, hexd = check.split(":", 1)
        bad = bad or digest(dest, algo) != hexd
    if bad:
        os.remove(dest)
        sys.exit(f"CHECKSUM MISMATCH {fname}: removed")
    if not want:
        e["sha256"] = digest(dest, "sha256"); e["size"] = os.path.getsize(dest)
        return True
    return False


def sources(data, lock):
    """bin/sources/: the GPL/LGPL source archives, kept in step with config/programs.json."""
    d = os.path.join(data, "bin", "sources"); os.makedirs(d, exist_ok=True)
    changed, keep, lines = False, {"SOURCES.txt"}, []
    for e in lock["sources"]["files"]:
        fname = e.get("file") or urllib.request.unquote(e["url"].rsplit("/", 1)[1])
        changed |= fetch_one(e, os.path.join(d, fname))
        keep.add(fname); lines.append(f"{fname}  {e['licence']}  {e['for']}\n  from {e['url']}\n  sha256 {e['sha256']}\n")
    for f in os.listdir(d):
        if f not in keep:
            os.remove(os.path.join(d, f))               # an older version no longer on the drive
    with open(os.path.join(d, "SOURCES.txt"), "w", encoding="utf-8", newline="\r\n") as f:
        f.write(SOURCES_TXT + "\n".join(lines))
    size = sum(os.path.getsize(os.path.join(d, f)) for f in os.listdir(d))
    print(f"sources: ok, bin/sources {size / 1e6:.0f} MB", flush=True)
    return changed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=conf().get("DATA_DIR", "/mnt/SURVIVAL_DATA"))
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    if not marker(a.data):
        sys.exit(f"no survival drive at {a.data}")
    lock = json.load(open(LOCK))
    stage = os.path.join(a.data, "staging", "programs"); os.makedirs(stage, exist_ok=True)
    changed = False
    if not a.only or "sources" in a.only:
        changed |= sources(a.data, lock)
    for system, progs in lock["systems"].items():
        if a.only and system not in a.only:
            continue
        files = {}
        for name in ("kiwix", "llama", "python", "numpy"):
            e = progs[name]
            url, fname, check = resolve(e)
            dest = os.path.join(stage, f"{system}--{fname}")
            want = e.get("sha256")                      # ours, once recorded
            if not (os.path.exists(dest) and want and digest(dest, "sha256") == want):
                print(f"{system}: downloading {fname}", flush=True)
                get(url, dest)
            algo, hexd = check.split(":", 1)
            if digest(dest, algo) != hexd or (want and digest(dest, "sha256") != want):
                os.remove(dest)
                sys.exit(f"CHECKSUM MISMATCH {system} {fname}: removed, nothing installed for {system}")
            if not want:
                e["sha256"] = digest(dest, "sha256"); e["size"] = os.path.getsize(dest); changed = True
            files[name] = dest
        base = os.path.join(a.data, "bin", system)
        new = base + ".new"
        shutil.rmtree(new, ignore_errors=True); os.makedirs(new)
        for name in ("kiwix", "llama", "python"):
            unpack(files[name], os.path.join(new, name))
        sp = site_packages(os.path.join(new, "python"), system)
        with zipfile.ZipFile(files["numpy"]) as z:
            z.extractall(sp)
        if system.startswith("windows"):
            # kiwix-serve and llama-server need the Microsoft C++ runtime, which not every PC has. Its files are
            # redistributable app-locally: vcruntime140*.dll come with the Python build, msvcp140.dll with numpy
            # (renamed by delvewheel; Windows loads by file name, so it is copied back under its own name).
            import glob
            py = os.path.join(new, "python")
            msvcp = glob.glob(os.path.join(sp, "numpy.libs", "msvcp140-*.dll"))
            if not msvcp:
                sys.exit("numpy for Windows no longer carries msvcp140: find another source before using this build")
            for prog in ("kiwix", "llama"):
                for f in ("vcruntime140.dll", "vcruntime140_1.dll"):
                    shutil.copy2(os.path.join(py, f), os.path.join(new, prog, f))
                shutil.copy2(msvcp[0], os.path.join(new, prog, "msvcp140.dll"))
        extra = {}
        if system == "linux-x86_64":
            # llama-server needs libgomp.so.1 (OpenMP), missing on some installs; its RUNPATH is $ORIGIN, so a copy
            # next to it is used. Taken from this machine's libgomp1 (GCC runtime, redistributable: GPL-3 + GCC
            # Runtime Library Exception); the package version is recorded in PROGRAMS.json.
            gomp = "/usr/lib/x86_64-linux-gnu/libgomp.so.1"
            if not os.path.exists(gomp):
                sys.exit("libgomp.so.1 not found here: install libgomp1 (or run on Ubuntu x86_64)")
            shutil.copy2(os.path.realpath(gomp), os.path.join(new, "llama", "libgomp.so.1"))
            v = subprocess.run(["dpkg-query", "-W", "-f", "${Version}", "libgomp1"], capture_output=True, text=True).stdout
            extra["libgomp1"] = v or "unknown"
        trim(os.path.join(new, "python"))
        json.dump({"made": time.strftime("%Y-%m-%dT%H:%M:%S"), "from": {n: os.path.basename(f) for n, f in files.items()},
                   **({"also": extra} if extra else {})},
                  open(os.path.join(new, "PROGRAMS.json"), "w"), indent=1)
        old = base + ".old"
        shutil.rmtree(old, ignore_errors=True)
        if os.path.exists(base):
            os.rename(base, old)
        os.rename(new, base)
        shutil.rmtree(old, ignore_errors=True)
        size = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(base) for f in fs)
        print(f"{system}: ok, bin/{system} {size / 1e6:.0f} MB", flush=True)
    if changed:
        write_json(LOCK, lock)
        print(f"recorded sha256 pins in {LOCK}")


if __name__ == "__main__":
    main()
