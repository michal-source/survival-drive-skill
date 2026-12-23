#!/usr/bin/env python3
"""drive_menu_demo.py WORKDIR [--port 8086]

The start menu and the /copy, /updater pages of the librarian app on a small made-up drive, without the librarian (no models, no
real drive): WORKDIR/src is the source drive, WORKDIR/new-drive* folders are offered as targets (new-drive is made empty).
For trying the menu in a browser and for tests/m5/test_drive_menu.sh.
"""
import argparse, glob, hashlib, json, os, sys
from http.server import ThreadingHTTPServer
R = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(R, "app"))


def make_drive(s):
    import libzim.writer as w

    class P(w.Item):
        def __init__(self, n): self.n = n
        def get_path(self): return "index.html"
        def get_title(self): return self.n
        def get_mimetype(self): return "text/html"
        def get_contentprovider(self): return w.StringProvider(f"<html><body>{self.n} " + os.urandom(400000).hex() + "</body></html>")
        def get_hints(self): return {w.Hint.FRONT_ARTICLE: True}
    house = os.path.join("manuals", "home", "oven")      # the user's house manuals: never in shareable copies
    for d in ("zim", "models", "index/a_2026-01.light", house, "manuals/general", "quickcards"):
        os.makedirs(os.path.join(s, d), exist_ok=True)
    for n in ("a", "b"):
        with w.Creator(f"{s}/zim/{n}_2026-01.zim").config_indexing(False, "eng") as c:
            c.set_mainpath("index.html"); c.add_metadata("Title", n); c.add_metadata("Language", "eng"); c.add_item(P(n))
    open(f"{s}/models/m.gguf", "wb").write(os.urandom(3_000_000))
    open(f"{s}/index/a_2026-01.light/docs.tsv", "w").write("x\n")
    open(os.path.join(s, house, "oven.pdf"), "w").write("my oven\n")
    open(f"{s}/manuals/general/obd.pdf", "w").write("obd\n")
    open(f"{s}/quickcards/cards.json", "w").write("{\"cards\": []}\n")
    sha = lambda p: hashlib.sha256(open(os.path.join(s, p), "rb").read()).hexdigest()
    it = lambda f, k, sh: {"name": os.path.basename(f), "file": f, "kind": k, "size": os.path.getsize(os.path.join(s, f)), "sha256": sha(f),
                           "version": "2026-01", "installed": "2026-01-02T00:00:00+01:00", "min_age_days": 30, "shareable": sh, "licence": "CC BY-SA" if sh else "personal use only"}
    json.dump({"format": 1, "items": {"wikipedia_en_all_nopic": it("zim/a_2026-01.zim", "zim", True),
                                      "medlineplus.gov_en_all": it("zim/b_2026-01.zim", "zim", False),
                                      "qwen-2b": it("models/m.gguf", "model", True)}}, open(f"{s}/manifest.json", "w"))
    json.dump({"areas": {}, "fallback_items": []}, open(f"{s}/index/topics.json", "w"))
    json.dump({"label": "SURVIVAL", "reserve_gb": 0.001, "created": "2026-01-01T00:00:00+01:00", "profile": "lite"},
              open(f"{s}/.survival-drive.json", "w"))


class Lib:      # what make_handler needs from the librarian
    def __init__(self, data): self.data, self.books = data, {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("work"); ap.add_argument("--port", type=int, default=8086)
    a = ap.parse_args()
    src, new = os.path.join(a.work, "src"), os.path.join(a.work, "new-drive")
    if not os.path.exists(os.path.join(src, "manifest.json")):
        make_drive(src)
    os.makedirs(new, exist_ok=True)
    os.environ["SD_UI_DIR"] = os.path.join(a.work, "ui")     # never the real menu's job status
    import server
    print(f"drive menu demo on http://127.0.0.1:{a.port}/  source {src}  target {new}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", a.port), server.make_handler(Lib(src), "http://127.0.0.1:8090", sorted(glob.glob(new + "*")))).serve_forever()


if __name__ == "__main__":
    main()
