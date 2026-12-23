"""Shared helpers for the survival-drive tools: config, drive guard, aria2 RPC, manifest."""
import hashlib, json, os, platform, shutil, sys, datetime, urllib.request
try:
    import fcntl                     # Linux / Mac
except ImportError:                  # Windows: the copy tools run there too (FileLock uses msvcrt)
    fcntl = None

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.expanduser("~/.local/state/survival-drive")
SECRET = os.path.join(STATE, "aria2", "rpc-secret")
LOCAL_CONF = os.path.expanduser("~/.config/survival-drive/local.conf")
MARKER = ".survival-drive.json"
PAUSE = 75   # exit code: "paused, not failed" (drive missing, low space)


def system():
    """bin/<system>/ folder name on the drive for this computer: linux-x86_64, windows-x86_64, macos-arm64, ..."""
    m = platform.machine().lower()
    arch = "arm64" if m in ("arm64", "aarch64") else "x86_64" if m in ("x86_64", "amd64") else m
    return ("windows" if os.name == "nt" else "macos" if sys.platform == "darwin" else "linux") + "-" + arch


def program(data, folder, name):
    """A bundled program: this machine's vendor/<folder>/ (an updating computer), else the drive's
    bin/<system>/<folder>/ (any computer started from the drive). None if neither has it."""
    exe = name + (".exe" if os.name == "nt" else "")
    for p in (os.path.join(REPO, "vendor", folder, exe), os.path.join(data or "", "bin", system(), folder, exe)):
        if os.path.isfile(p):
            return p
    return None


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def conf():
    """config/sd.conf, then ~/.config/survival-drive/local.conf (machine-local overrides)."""
    c = {}
    for p in (os.path.join(REPO, "config", "sd.conf"), LOCAL_CONF):
        if os.path.exists(p):
            for line in open(p):
                line = line.split("#", 1)[0].strip()
                if "=" in line:
                    k, v = line.split("=", 1)
                    c[k.strip()] = v.strip().strip('"')
    return c


def mount_of(path):
    """(fstype, source) of the real filesystem mounted exactly at path, or None.
    autofs placeholders (fstab x-systemd.automount) don't count as a mounted drive."""
    path = os.path.realpath(path)
    hit = None
    try:
        with open("/proc/mounts") as f:
            for l in f:
                src, mnt, fs = l.split()[:3]
                if mnt.replace("\\040", " ") == path and fs != "autofs":
                    hit = (fs, src)   # last entry wins (stacked mounts)
    except OSError:
        return None
    return hit


def marker(data):
    try:
        with open(os.path.join(data, MARKER)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def guard(data, need_bytes=0):
    """None if the drive is usable for writing need_bytes more, else a plain-language reason."""
    if not mount_of(data):
        return f"drive not mounted at {data}"
    m = marker(data)
    if not m:
        return f"{data} is mounted but has no {MARKER} (not a survival drive?)"
    try:
        free = shutil.disk_usage(data).free
    except OSError as e:
        return f"cannot read free space on {data}: {e}"
    reserve = float(m.get("reserve_gb", 150)) * 1e9
    if free < need_bytes + reserve:
        return (f"not enough free space on {m.get('label', data)}: need "
                f"{need_bytes/1e9:.2f} GB + {reserve/1e9:.0f} GB reserve, have {free/1e9:.2f} GB")
    return None


def rpc(method, *params, wait=300):
    """aria2 JSON-RPC call. If the daemon is down (restarting, still starting after boot),
    keep trying for up to `wait` seconds. aria2's own errors (HTTP 400, e.g. unknown gid)
    are raised at once."""
    import time, urllib.error
    token = "token:" + open(SECRET).read().strip()
    body = json.dumps({"jsonrpc": "2.0", "id": "sd", "method": method,
                       "params": [token, *params]}).encode()
    t0 = time.time()
    while True:
        req = urllib.request.Request("http://127.0.0.1:6800/jsonrpc", body,
                                     {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)["result"]
        except urllib.error.HTTPError:
            raise
        except (urllib.error.URLError, ConnectionError):
            if time.time() - t0 > wait:
                raise
            time.sleep(3)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def write_json(path, obj):
    """Atomic write: temp file in the same folder, fsync, rename over."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


class FileLock:
    def __init__(self, path):
        self.path = path
    def __enter__(self):
        self.f = open(self.path, "a")
        if fcntl:
            fcntl.flock(self.f, fcntl.LOCK_EX)
        else:
            import msvcrt
            self.f.seek(0)
            msvcrt.locking(self.f.fileno(), msvcrt.LK_LOCK, 1)
        return self
    def __exit__(self, *a):
        if fcntl:
            fcntl.flock(self.f, fcntl.LOCK_UN)
        else:
            import msvcrt
            self.f.seek(0)
            msvcrt.locking(self.f.fileno(), msvcrt.LK_UNLCK, 1)
        self.f.close()


def drive_settings(data, config=None):
    """Put the librarian's settings on the drive, from config/: index/topics.json (only items the drive holds,
    so a copy given away names nothing it left out), index/cs-terms.json, quickcards/cards.json. Rewrites a file
    only if it changed. Returns the files written."""
    config = config or os.path.join(REPO, "config")
    items = set(json.load(open(os.path.join(data, "manifest.json")))["items"])

    def only_here(obj):
        if isinstance(obj, dict):
            return {k: [i for i in v if i in items] if k == "items" and isinstance(v, list) else only_here(v)
                    for k, v in obj.items()}
        return obj
    out = []
    for src, dst, fix in (("topics.json", "index/topics.json", only_here), ("cs-terms.json", "index/cs-terms.json", None),
                          ("quickcards.json", "quickcards/cards.json", None)):
        s = os.path.join(config, src)
        if not os.path.exists(s):
            continue
        obj = json.load(open(s, encoding="utf-8"))
        obj = fix(obj) if fix else obj
        d = os.path.join(data, *dst.split("/"))
        try:
            if json.load(open(d, encoding="utf-8")) == obj:
                continue
        except (OSError, ValueError):
            pass
        os.makedirs(os.path.dirname(d), exist_ok=True)
        write_json(d, obj); out.append(dst)
    return out
