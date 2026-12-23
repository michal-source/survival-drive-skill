#!/usr/bin/env python3
"""Survival Drive launcher for Windows, Mac and Linux (run by start.bat / start.command / start.sh at the drive's top).

Runs everything from the drive, nothing is installed: bin/<system>/{kiwix,llama,python}, the app from
builder/template/app. Starts, all on 127.0.0.1 only: kiwix-serve (8081), embedding server (8083), the tier 0
model (8082) if there is memory for it, and the menu app (8080); then opens the browser on the menu.
Whatever can't start is skipped; the app falls back (word search, no-AI answers). If the menu is already
running, it only opens the browser. Closing this window stops everything.
  launch.py [--live] [--no-browser]
"""
import glob, os, platform, shutil, signal, socket, subprocess, sys, tempfile, time, urllib.request, webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))                 # <drive>/builder/template/drive
TOOLS = os.path.dirname(HERE)                                      # <drive>/builder/template
D = os.path.dirname(os.path.dirname(TOOLS))                        # the drive
if not os.path.exists(os.path.join(D, "manifest.json")):           # run from a checkout of the tools
    D = os.environ.get("SD_DRIVE") or D
WIN = os.name == "nt"
# Python's cache files go to temp: never write onto the drive (slow, and the drive may be read-only)
os.environ.setdefault("PYTHONPYCACHEPREFIX", os.path.join(tempfile.gettempdir(), "survival-drive-pycache"))
sys.pycache_prefix = sys.pycache_prefix or os.environ["PYTHONPYCACHEPREFIX"]
MAC = sys.platform == "darwin"


def say(cs, en=""):
    print(cs + (f"  /  {en}" if en else ""), flush=True)


def system():
    m = platform.machine().lower()
    arch = "arm64" if m in ("arm64", "aarch64") else "x86_64" if m in ("x86_64", "amd64") else m
    return ("windows" if WIN else "macos" if MAC else "linux") + "-" + arch


def free_mb():
    """Memory the model can use, MB (available, not total)."""
    try:
        if WIN:
            import ctypes

            class M(ctypes.Structure):
                _fields_ = [("l", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                            ("avail", ctypes.c_ulonglong), ("a", ctypes.c_ulonglong), ("b", ctypes.c_ulonglong),
                            ("c", ctypes.c_ulonglong), ("d", ctypes.c_ulonglong), ("e", ctypes.c_ulonglong)]
            m = M(); m.l = ctypes.sizeof(M)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.avail // 2**20
        if MAC:
            out = subprocess.run(["vm_stat"], capture_output=True, text=True).stdout
            page = int(out.split("page size of")[1].split()[0])
            pages = sum(int(l.split(":")[1].strip(" .")) for l in out.splitlines()
                        if l.startswith(("Pages free", "Pages inactive", "Pages speculative", "Pages purgeable")))
            return pages * page // 2**20
        for l in open("/proc/meminfo"):
            if l.startswith("MemAvailable"):
                return int(l.split()[1]) // 1024
    except Exception:
        pass
    return 0


def busy(port):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def up(url):
    try:
        urllib.request.urlopen(url, timeout=2).read(1)
        return True
    except Exception:
        return False


class Services:
    def __init__(self, log):
        self.log, self.procs = log, {}

    def run(self, name, cmd):
        if not os.path.exists(cmd[0]):
            say(f"chybí {name}: {cmd[0]}", f"missing {name}")
            return False
        f = open(os.path.join(self.log, name + ".log"), "w")
        kw = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if WIN else {"start_new_session": True}
        try:
            self.procs[name] = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                                cwd=D, **kw)
        except OSError as e:
            say(f"{name} nejde spustit: {e}", f"{name} cannot start")
            return False
        return True

    def wait(self, name, url, secs=180):
        p = self.procs.get(name)
        for _ in range(secs):
            if up(url):
                say(f"připraveno: {name}", f"ready: {name}")
                return True
            if p is None or p.poll() is not None:
                tail = open(os.path.join(self.log, name + ".log"), errors="replace").read()[-400:]
                say(f"{name} se zastavil / stopped:\n{tail}")
                return False
            time.sleep(1)
        say(f"{name} není připraven ani po {secs} s", f"{name} not ready after {secs} s")
        return False

    def stop(self):
        for p in self.procs.values():
            if p.poll() is None:
                try:
                    p.terminate()
                except OSError:
                    pass
        for p in self.procs.values():
            try:
                p.wait(5)
            except Exception:
                p.kill()


def model(free, threads=None, sysname=None):
    """The largest model this computer answers with in about the time the 2B takes on a 4-core mini PC
    (~40 s for a question). Measured there (2026-12-23, 4 threads, CPU): the 4B reads text 2.6x and writes
    2.1x slower than the 2B, so it needs about twice the cores; the 9B about four times. Apple silicon runs
    them on its graphics (Metal), so there memory decides. Health answers quote articles, not the model.
    SD_MODEL=0.8B|2B|4B|9B|none overrides (if that file is on the drive)."""
    def pick(size):
        fs = glob.glob(os.path.join(D, "models", f"Qwen3.5-{size}-*.gguf")) or \
            glob.glob(os.path.join(D, "models", f"*qwen3.5-{size.lower()}*.gguf"))
        return (sorted(f for f in fs if "mmproj" not in f.lower()) or [None])[0]
    want = os.environ.get("SD_MODEL")
    if want:
        return None if want.lower() == "none" else pick(want.upper())
    threads = threads or os.cpu_count() or 2
    sysname = sysname or system()
    metal = sysname == "macos-arm64"
    ladder = [("9B", 9000, 24), ("4B", 4500, 12), ("2B", 3000, 0), ("0.8B", 1500, 0)]
    for size, mem, cores in ladder:
        if metal and size in ("9B", "4B"):
            mem, cores = {"9B": 8000, "4B": 4500}[size], 0
        if free >= mem and threads >= cores:
            m = pick(size)
            if m:
                return m
    return None


def main():
    live = "--live" in sys.argv
    browser = not live and "--no-browser" not in sys.argv
    menu = "http://127.0.0.1:8080/"
    say("Survival Drive se spouští…", "Survival Drive is starting…")
    if busy(8080):
        say("Už běží, otevírám menu.", "Already running, opening the menu.")
        if browser:
            webbrowser.open(menu)
        return
    sysname = system()
    B = os.environ.get("SD_BIN") or os.path.join(D, "bin", sysname)   # SD_BIN: a temp copy (drive mounted noexec)
    exe = ".exe" if WIN else ""
    if not os.path.isdir(B):
        say(f"Pro tento počítač ({sysname}) nejsou na disku programy.",
            f"No programs for this computer ({sysname}) on the drive.")
        say("Knihovnu lze i tak otevřít v aplikaci Kiwix (kiwix.org).", "You can still open the library in the Kiwix app.")
        return 1
    log = os.path.join(tempfile.gettempdir(), "survival-drive")
    os.makedirs(log, exist_ok=True)
    S = Services(log)
    stopping = []

    def bye(*_):
        if not stopping:
            stopping.append(1)
            say("Zastavuji…", "Stopping…")
            S.stop()
        sys.exit(0)
    signal.signal(signal.SIGINT, bye)
    signal.signal(signal.SIGTERM, bye)
    if WIN:
        signal.signal(signal.SIGBREAK, bye)
    try:
        lib = os.path.join(D, "zim", "library.xml")
        S.run("kiwix", [os.path.join(B, "kiwix", "kiwix-serve" + exe), "--address=127.0.0.1", "--port=8081",
                        "--monitorLibrary", "--library", lib])
        llama = os.path.join(B, "llama", "llama-server" + exe)
        emb = (sorted(glob.glob(os.path.join(D, "models", "multilingual-e5-small*.gguf"))) or [None])[0]
        if emb:
            S.run("embed", [llama, "-m", emb, "--embedding", "--pooling", "mean", "-t", "2", "-tb", "2", "-np", "1",
                            "-c", "512", "-b", "512", "-ub", "512", "--host", "127.0.0.1", "--port", "8083"])
        free = free_mb(); m = model(free)
        if m:
            S.run("llm", [llama, "-m", m, "-c", "4096", "-t", str(os.cpu_count() or 2), "-np", "1",
                          "--host", "127.0.0.1", "--port", "8082"])
            say(f"model: {os.path.basename(m)} (volná paměť / free memory {free} MB)")
        else:
            say(f"bez AI modelu: málo volné paměti ({free} MB)", f"no AI model: {free} MB free memory")
        S.wait("kiwix", "http://127.0.0.1:8081/")
        if emb:
            S.wait("embed", "http://127.0.0.1:8083/health")
        if m:
            S.wait("llm", "http://127.0.0.1:8082/health", 300)
        py = os.path.join(B, "python", "python.exe" if WIN else "bin/python3")
        if not os.path.exists(py):
            py = sys.executable
        S.run("app", [py, os.path.join(TOOLS, "app", "server.py"), "--data", D, "--port", "8080",
                      "--kiwix", "http://127.0.0.1:8081", "--llm", "http://127.0.0.1:8082",
                      "--emb", "http://127.0.0.1:8083", "--topics", os.path.join(D, "index", "topics.json")])
        if not S.wait("app", menu, 60):
            return 1
        if browser:
            webbrowser.open(menu)
        say("Menu je otevřené v prohlížeči. Toto okno nechte otevřené; jeho zavřením se vše zastaví.",
            "The menu is open in the browser. Keep this window open; closing it stops everything.")
        while all(p.poll() is None for n, p in S.procs.items() if n in ("app", "kiwix")):
            time.sleep(2)
        say("Některá služba skončila, zastavuji vše.", "A service stopped; stopping all.")
        return 1
    finally:
        S.stop()


if __name__ == "__main__":
    sys.exit(main() or 0)
