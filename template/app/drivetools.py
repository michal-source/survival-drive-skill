"""Drive menu for the librarian app (/drive): copy this drive, make this computer the updating machine,
approve updates. Everything runs as the logged-in user; the one step that needs the computer's password
(installing system packages) asks for it through the system's own dialog (pkexec), typed by the user.

One job at a time. Jobs run the same command-line tools a technical user would (bin/sd-clone,
setup/updating-machine.sh, tools/update.sh), so the menu adds no second way of doing things.
"""
import importlib.machinery, importlib.util, json, os, platform, re, shutil, signal, subprocess, sys, threading, time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(REPO, "bin")
STATE = os.path.expanduser("~/.local/state/survival-drive")
UI = os.environ.get("SD_UI_DIR") or os.path.join(STATE, "ui")      # tests use their own
WIN = os.name == "nt"
ESP = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"     # EFI system partition: never offered
TARGET_FS = {"exfat", "vfat", "ntfs", "ntfs3", "fuseblk", "ext4", "btrfs", "xfs"}
PROFILES = [("lite", "Malá / small", "nejdůležitější: zdraví, voda, jídlo, opravy, Wikipedie bez obrázků"),
            ("core-1tb", "Střední / medium", "základ pro 1 TB disk"),
            ("hdd-1tb", "Velká / large", "skoro vše, co je na tomto disku"),
            (None, "Celá / everything", "vše, co je na tomto disku")]


def _load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    m = importlib.util.module_from_spec(spec)
    sys.path.insert(0, BIN)
    loader.exec_module(m)
    return m


clone = _load("sd_clone", os.path.join(BIN, "sd-clone"))


def live_system():
    try:
        return "boot=casper" in open("/proc/cmdline").read() or os.path.exists("/run/survival-drive-live")
    except OSError:
        return False


def windows_drives():
    """[(root "E:\\", label, fs)] for the drive letters a copy could go to: removable and fixed drives
    except the one Windows runs from. Windows opens plugged-in drives itself, so there is no "closed" list."""
    import ctypes
    k = ctypes.windll.kernel32
    sysdrive = os.path.normcase(os.environ.get("SystemDrive", "C:") + "\\")
    fsmap = {"NTFS": "ntfs", "EXFAT": "exfat", "FAT32": "vfat", "FAT": "vfat", "REFS": "refs"}
    out, mask = [], k.GetLogicalDrives()
    for i in range(26):
        if not mask & (1 << i):
            continue
        root = chr(65 + i) + ":\\"
        if os.path.normcase(root) == sysdrive or k.GetDriveTypeW(root) not in (2, 3):   # 2 removable, 3 fixed
            continue
        label, fs = ctypes.create_unicode_buffer(261), ctypes.create_unicode_buffer(261)
        if not k.GetVolumeInformationW(root, label, 261, None, None, None, fs, 261):
            continue                                      # empty card reader, unreadable disk
        out.append((root, label.value or root[:2], fsmap.get(fs.value.upper(), fs.value.lower())))
    return out


def drives(src, extra=()):
    """Drives (mounted folders) a copy could go to, and removable disks that are plugged in but not opened."""
    src = os.path.realpath(src)
    if WIN:
        out = []
        for root, label, fs in windows_drives():
            if clone.inside(src, root):
                continue                                  # this survival drive
            m = clone.marker(root) or {}
            if m and not m.get("clone_of"):
                continue                                  # another survival drive (not a copy): never offered
            out.append(describe(root, src, fs, root[:2], label))
        out += [describe(os.path.realpath(p), src, "test", "test folder") for p in extra if os.path.isdir(p)]
        return out, []
    out, seen = [], set()
    try:
        mounts = [l.split()[:3] for l in open("/proc/mounts")]
    except OSError:
        mounts = []
    for dev, mnt, fs in mounts:
        mnt = mnt.replace("\\040", " ")
        if fs not in TARGET_FS or not mnt.startswith(("/media/", "/run/media/", "/mnt/")) or mnt in seen:
            continue
        if mnt == src or src.startswith(mnt + "/") or os.path.basename(mnt) == "SURVIVAL_OS":
            continue
        seen.add(mnt)
        m = clone.marker(mnt) or {}
        if m and not m.get("clone_of"):
            continue                                      # another survival drive (not a copy): never offered
        out.append(describe(mnt, src, fs, dev))
    for p in extra:
        if os.path.isdir(p):
            out.append(describe(os.path.realpath(p), src, "test", "test folder"))
    closed = []
    try:
        j = json.loads(subprocess.run(["lsblk", "-J", "-b", "-o", "NAME,PATH,RM,HOTPLUG,TRAN,SIZE,FSTYPE,LABEL,PARTLABEL,PARTTYPE,MOUNTPOINT,TYPE"],
                                      capture_output=True, text=True, timeout=10).stdout or "{}")
        for d in j.get("blockdevices", []):
            if d.get("type") != "disk" or not (d.get("rm") or d.get("hotplug") or d.get("tran") == "usb"):
                continue
            kids = d.get("children") or []
            if any(p.get("mountpoint") and (p["mountpoint"] == src or src.startswith(p["mountpoint"] + "/")) or
                   p.get("partlabel") in ("SURVIVAL_DATA", "SURVIVAL_OS") for p in kids):
                continue                                  # a survival drive (this one or another): never a target
            for p in kids:
                if p.get("parttype") == ESP or p.get("label") in ("SD_EFI", "SURVIVAL_OS"):
                    continue
                if p.get("fstype") in TARGET_FS and not p.get("mountpoint"):
                    closed.append({"dev": p["path"], "label": p.get("label") or "", "size": int(p.get("size") or 0),
                                   "fs": p.get("fstype")})
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return out, closed


def describe(mnt, src, fs, dev, label=None):
    label = label or os.path.basename(mnt.rstrip(os.sep)) or mnt
    try:
        du = shutil.disk_usage(mnt)
        names = [n for n in os.listdir(mnt) if n not in clone.SYSTEM_NAMES]
    except OSError as e:
        return {"path": mnt, "label": label, "fs": fs, "error": str(e)}
    m = clone.marker(mnt) or {}
    d = {"path": mnt, "label": label, "fs": fs, "dev": dev, "size": du.total, "free": du.free,
         "files": len(names), "copy": bool(m.get("clone_of")), "copy_shareable": m.get("shareable")}
    why = clone.refuse(src, mnt, alongside=True)
    if why:                                               # the tool's reason, in plain words for the menu
        clash = sorted(set(names) & clone.OURS)
        why = (f"Na disku už jsou složky jiného programu ({', '.join(clash)}), proto na něj nic nezapíšu. "
               f"Použijte prázdný disk. / The drive already has folders from something else; use an empty drive."
               if clash else "Na tento disk kopii udělat nejde. / A copy can't go on this drive.")
    if fs == "vfat":
        why = why or ("Disk je naformátovaný jako FAT32, kam se nevejdou soubory větší než 4 GB. "
                      "Naformátujte ho jako exFAT (v aplikaci Disky nebo ve Windows) a připojte znovu. / "
                      "FAT32 can't hold files over 4 GB: format it as exFAT first.")
    elif not os.access(mnt, os.W_OK):
        why = why or "Na disk nelze zapisovat (jen pro čtení). / The drive is read-only."
    d["refused"] = why
    return d


def options(src, dst):
    """Size of each choice (for someone else = shareable only), and whether it fits."""
    free = shutil.disk_usage(dst).free
    names = {k: v.get("name") or k for k, v in json.load(open(os.path.join(src, "manifest.json")))["items"].items()}
    res = []
    for shareable in (False, True):
        for prof, name, about in PROFILES:
            try:
                e = clone.estimate(src, dst, shareable, prof)
            except (OSError, ValueError) as ex:
                e = {"error": str(ex), "need": 0, "total": 0, "items": 0, "left": {}}
            if not e.get("items"):
                continue                                  # nothing of this size is on this drive
            e["left"] = sorted(names.get(i, i) for i in e.get("left", {}))
            res.append({"shareable": shareable, "profile": prof, "name": name, "about": about, **e,
                        "fits": e.get("need", 0) <= free})
    # smallest first; drop a size that adds nothing over a smaller one (a drive holding only "lite")
    out, last = [], {}
    for r in sorted(res, key=lambda r: (r["shareable"], r["total"], r["profile"] is None)):
        if r["total"] <= last.get(r["shareable"], -1):
            continue
        last[r["shareable"]] = r["total"]
        out.append(r)
    return {"free": free, "options": out}


# ---------------------------------------------------------------- jobs

class Jobs:
    """One background job at a time; its output goes to a log the page polls."""

    def __init__(self):
        os.makedirs(UI, exist_ok=True)
        self.lock = threading.Lock()
        self.proc, self.job = None, self._read()

    def _read(self):
        try:
            j = json.load(open(os.path.join(UI, "job.json")))
            if j.get("state") == "running":               # the app restarted meanwhile
                j["state"] = "stopped"
            return j
        except (OSError, ValueError):
            return None

    def _save(self):
        tmp = os.path.join(UI, "job.json.tmp")
        json.dump(self.job, open(tmp, "w"), ensure_ascii=False)
        os.replace(tmp, os.path.join(UI, "job.json"))

    def busy(self):
        return bool(self.proc and self.proc.poll() is None)

    def start(self, kind, title, cmd, then=None, **extra):
        with self.lock:
            if self.busy():
                return "Už běží jiná úloha. / Another task is running."
            log = os.path.join(UI, "job.log")
            self.job = {"kind": kind, "title": title, "cmd": cmd, "state": "running", "started": time.time(), "rc": None, **extra}
            self._save()
            f = open(log, "w")
            group = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if WIN else {"start_new_session": True}
            self.proc = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd=REPO,
                                         env={**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}, **group)
            threading.Thread(target=self._wait, args=(self.proc, f, then), daemon=True).start()
        return None

    def _wait(self, p, f, then):
        rc = p.wait()
        f.close()
        with self.lock:
            if self.job.get("state") == "running":
                self.job.update(state="done" if rc == 0 else "failed", rc=rc, finished=time.time())
                self._save()
        if then and rc == 0:
            then()

    def stop(self):
        with self.lock:
            if not self.busy():
                return
            if WIN:                                       # the job and what it started
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.proc.pid)], capture_output=True)
            else:
                os.killpg(self.proc.pid, signal.SIGTERM)
            self.job.update(state="stopped", finished=time.time())
            self._save()

    def clear(self):
        with self.lock:
            if not self.busy():
                self.job = None
                for n in ("job.json", "job.log"):
                    try:
                        os.remove(os.path.join(UI, n))
                    except OSError:
                        pass

    def status(self):
        if not self.job:
            return {"state": "none"}
        try:
            lines = open(os.path.join(UI, "job.log"), errors="replace").read().splitlines()
        except OSError:
            lines = []
        j = dict(self.job, log=lines[-40:])
        prog = [l for l in lines if re.match(r"\s+[\d.]+ GB / [\d.]+ GB copied", l)]
        if prog:
            m = re.match(r"\s+([\d.]+) GB / ([\d.]+) GB copied, (\d+) MB/s", prog[-1])
            done, need, speed = float(m[1]), float(m[2]), int(m[3])
            j["progress"] = {"done_gb": done, "need_gb": need, "mb_s": speed,
                             "eta_min": round((need - done) * 1000 / speed / 60) if speed else None}
        steps = [l[5:] for l in lines if l.startswith("STEP ")]
        if steps:
            j["step"] = steps[-1]
        return j


# ---------------------------------------------------------------- updating machine

def machine_id():
    try:
        return open("/etc/machine-id").read().strip()[:12]
    except OSError:
        return platform.node()


def updater_state(data):
    """Is this computer the updating machine for this drive, another one, or none?"""
    m = clone.marker(data) or {}
    u = m.get("updater") or {}
    here = sys.platform.startswith("linux") and os.path.exists(os.path.join(STATE, "queue")) and \
        subprocess.run(["systemctl", "--user", "is-enabled", "-q", "sd-worker.service"]).returncode == 0
    return {"this_is_updater": here and (not u or u.get("id") == machine_id()),
            "installed_here": here, "drive_updater": u, "me": {"id": machine_id(), "host": platform.node()},
            "live": live_system(), "has_apt": bool(shutil.which("apt-get")), "has_pkexec": bool(shutil.which("pkexec"))}


def pending_updates(data=None):
    try:
        p = json.load(open(os.path.join(STATE, "pending-updates.json")))
    except (OSError, ValueError):
        return None
    if data and os.path.realpath(p.get("data") or "") != os.path.realpath(data):
        return None                                       # a check made for another drive
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    return {"checked": p.get("checked"), "items": [
        {"id": k, "from": v.get("from"), "to": v.get("version"), "size": v.get("size", 0),
         "ready": (v.get("held_until") or "")[:19] <= now, "held_until": (v.get("held_until") or "")[:10]}
        for k, v in sorted(p.get("items", {}).items())]}


FILL = ["lite", "core-1tb", "hdd-1tb", "full-2tb"]


def plans(data):
    """The sizes worked out by "update.sh --plan" for this drive (the menu's "Fill the drive")."""
    out = []
    for p in FILL:
        try:
            x = json.load(open(os.path.join(STATE, f"plan-{p}.json")))
        except (OSError, ValueError):
            continue
        if os.path.realpath(x.get("data") or "") == os.path.realpath(data):
            free = shutil.disk_usage(data).free
            x["fits"] = x["to_download"] + x["reserve"] <= free
            out.append(x)
    return out


def downloads(data):
    """Downloads and index builds of this drive in the queue: running, waiting, failed (with the reason)."""
    try:
        st = json.loads(subprocess.run([sys.executable, os.path.join(BIN, "sd"), "status", "--json"],
                                       capture_output=True, text=True, timeout=30).stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    mine = lambda j: data in " ".join(j.get("cmd") or []) and j.get("name", "").startswith(("install-", "index-", "build-"))
    pick = lambda j: {"id": j["id"], "name": j["name"].split("-", 1)[1], "attempts": j.get("attempts"),
                      "reason": j.get("reason"), "state": j.get("state")}
    return {"running": [pick(j) for j in st.get("running", []) if mine(j)],
            "queued": [pick(j) for j in st.get("queued", []) if mine(j)],
            "failed": [pick(j) for j in st.get("failed", []) if mine(j)]}


# ---------------------------------------------------------------- the HTTP side (called by server.py)

class Menu:
    def __init__(self, data, test_targets=()):
        self.data, self.test = os.path.realpath(data), list(test_targets)
        self.jobs = Jobs()
        self.py = sys.executable

    def state(self):
        man = json.load(open(os.path.join(self.data, "manifest.json")))
        ds, closed = drives(self.data, self.test)
        return {"src": {"label": (clone.marker(self.data) or {}).get("label", "?"), "items": len(man["items"]),
                        "used": sum(v["size"] for v in man["items"].values())},
                "drives": ds, "closed": closed, "job": self.jobs.status(),
                "updater": updater_state(self.data), "pending": pending_updates(self.data),
                "plans": plans(self.data), "downloads": downloads(self.data) if os.path.isdir(os.path.join(STATE, "queue")) else None}

    def _drive(self, path):
        for d in drives(self.data, self.test)[0]:
            if d["path"] == path:
                return d
        return None

    def options(self, target):
        d = self._drive(target)
        if not d:
            return {"error": "Disk nenalezen, klikněte na Obnovit. / Drive not found, press Refresh."}
        if d.get("refused"):
            return {"error": d["refused"]}
        return options(self.data, target)

    def post(self, path, body):
        """(dict answer). Every action is checked against what the page could have offered."""
        if path == "/api/drive/copy":
            d = self._drive(body.get("target"))
            if not d or d.get("refused"):
                return {"error": (d or {}).get("refused") or "Disk nenalezen. / Drive not found."}
            prof = body.get("profile")
            if prof not in [p for p, _, _ in PROFILES]:
                return {"error": "unknown size"}
            args = [d["path"], "--from", self.data, "--alongside"] + (["--shareable"] if body.get("shareable") else []) + \
                   (["--profile", prof] if prof else [])
            b = conf_value("BUILDER_GIT")
            if b and not os.path.isdir(os.path.join(self.data, "builder")):
                args += ["--builder-from", b]
            cmd = [self.py, "-u", "-c", COPY_JOB, self.py, os.path.join(BIN, "sd-clone"), os.path.join(BIN, "sd-verify"),
                   d["path"], *args]
            title = f"Kopie na disk {d['label']} / copy to {d['label']}"
            return {"error": self.jobs.start("copy", title, cmd, target=d["path"])}
        if path == "/api/drive/open":
            if body.get("dev") not in [c["dev"] for c in drives(self.data, self.test)[1]]:
                return {"error": "Disk nenalezen. / Drive not found."}
            r = subprocess.run(["udisksctl", "mount", "-b", body["dev"]], capture_output=True, text=True, timeout=60)
            return {} if r.returncode == 0 else {"error": "Disk se nepodařilo otevřít: " + (r.stderr or r.stdout).strip()}
        if path == "/api/drive/eject":
            d = self._drive(body.get("path"))
            if not d:
                return {"error": "Disk nenalezen. / Drive not found."}
            if d["fs"] == "test":
                return {}
            if WIN:
                return eject_windows(d["path"])
            r = subprocess.run(["udisksctl", "unmount", "-b", d["dev"]], capture_output=True, text=True, timeout=120)
            if r.returncode:
                return {"error": "Disk se nepodařilo vysunout (něco ho používá?): " + (r.stderr or r.stdout).strip()}
            disk = subprocess.run(["lsblk", "-no", "PKNAME", d["dev"]], capture_output=True, text=True).stdout.strip()
            if disk:
                subprocess.run(["udisksctl", "power-off", "-b", "/dev/" + disk], capture_output=True, timeout=60)
            return {"message": "Disk je vysunutý, můžete ho odpojit. / You can unplug the drive."}
        if path == "/api/drive/stop":
            self.jobs.stop(); return {}
        if path == "/api/drive/clear":
            self.jobs.clear(); return {}
        if path == "/api/drive/updater":
            u = updater_state(self.data)
            if u["live"] or not u["has_apt"]:
                return {"error": "Tento počítač to neumí (potřeba nainstalované Ubuntu). / This computer can't (needs installed Ubuntu)."}
            cmd = ["bash", os.path.join(REPO, "setup", "updating-machine.sh"), self.data] + (["--take-over"] if body.get("take_over") else [])
            return {"error": self.jobs.start("updater", "Nastavení aktualizačního počítače / setting up the updating computer", cmd)}
        if path in ("/api/drive/plan", "/api/drive/fill", "/api/drive/retry"):
            if not updater_state(self.data)["this_is_updater"]:
                return {"error": "Tento počítač disk neaktualizuje. / This computer is not the updating computer."}
            up = os.path.join(REPO, "tools", "update.sh")
            if path.endswith("plan"):
                cmd = ["bash", "-c", 'set -o pipefail; for p in "${@:2}"; do echo "STEP $p"; "$1" --data "$0" --plan "$p" | tail -3 || exit 1; done',
                       self.data, up, *FILL]
                return {"error": self.jobs.start("plan", "Počítám velikosti / working out the sizes", cmd)}
            if path.endswith("fill"):
                pl = {x["profile"]: x for x in plans(self.data)}
                x = pl.get(body.get("profile"))
                if not x:
                    return {"error": "Nejdřív spočítejte velikosti. / Work out the sizes first."}
                if not x["fits"]:
                    return {"error": "Tato velikost se na disk nevejde. / This size doesn't fit on the drive."}
                return {"error": self.jobs.start("fill", f"Plním disk: {x['profile']} / filling the drive",
                                                 [up, "--data", self.data, "--fill", x["profile"]])}
            failed = {j["id"] for j in ((downloads(self.data) or {}).get("failed") or [])}
            if body.get("id") not in failed:
                return {"error": "Takové stahování tu není. / No such download."}
            r = subprocess.run([sys.executable, os.path.join(BIN, "sd"), "retry", body["id"]], capture_output=True, text=True)
            return {} if r.returncode == 0 else {"error": (r.stderr or r.stdout).strip()}
        if path in ("/api/drive/check", "/api/drive/approve"):
            if not updater_state(self.data)["this_is_updater"]:
                return {"error": "Tento počítač disk neaktualizuje. / This computer is not the updating computer."}
            up = os.path.join(REPO, "tools", "update.sh")
            if path.endswith("check"):
                return {"error": self.jobs.start("check", "Kontrola aktualizací / checking for updates", [up, "--data", self.data, "--check"])}
            ok = {x["id"] for x in (pending_updates(self.data) or {}).get("items", []) if x["ready"]}
            ids = [i for i in body.get("ids") or [] if i in ok]
            if not ids:
                return {"error": "Nic k schválení. / Nothing to approve."}
            return {"error": self.jobs.start("approve", "Schválené aktualizace se stahují / approved updates queued",
                                             [up, "--data", self.data, "--approve", *ids])}
        return {"error": "not found"}


# The copy job: copy, then a quick check of the copy. Plain Python, so it runs the same on Linux and Windows.
COPY_JOB = """import subprocess, sys
py, clone, verify, target, *args = sys.argv[1:]
rc = subprocess.call([py, clone, *args])
if rc == 0:
    print("STEP kontrola kopie / checking the copy", flush=True)
    rc = subprocess.call([py, verify, "--quick", "--data", target])
sys.exit(rc)
"""


def eject_windows(root):
    """Ask Windows to eject the drive (the same as "Eject" in Explorer)."""
    ps = f"(New-Object -ComObject Shell.Application).Namespace(17).ParseName('{root[:2]}').InvokeVerb('Eject')"
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=60)
    for _ in range(10):
        time.sleep(1)
        if not os.path.exists(root):
            return {"message": "Disk je vysunutý, můžete ho odpojit. / You can unplug the drive."}
    return {"message": "Vysuňte disk ikonou „Bezpečně odebrat hardware“ dole vpravo, pak ho odpojte. / "
                       "Use “Safely Remove Hardware” (bottom right), then unplug the drive."}


def conf_value(key):
    for p in (os.path.join(REPO, "config", "sd.conf"), os.path.expanduser("~/.config/survival-drive/local.conf")):
        try:
            for line in open(p):
                line = line.split("#", 1)[0].strip()
                if line.startswith(key + "="):
                    val = line.split("=", 1)[1].strip().strip('"')
        except OSError:
            pass
    return locals().get("val")
