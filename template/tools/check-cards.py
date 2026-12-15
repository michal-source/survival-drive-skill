#!/usr/bin/env python3
"""check-cards.py [--kiwix URL]: is every line of config/quickcards.json still word for word in its source?
Reads drive books through kiwix-serve and the other sources from the web. Exit 1 on any difference."""
import html, json, os, re, subprocess, sys, urllib.parse
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
K = sys.argv[sys.argv.index("--kiwix") + 1] if "--kiwix" in sys.argv else "http://127.0.0.1:8090"


def fetch(u):
    u = urllib.parse.quote(u, safe="%/:?&=#+,;@()")
    return subprocess.run(["curl", "-sSfL", "-m", "40", u], check=True, capture_output=True).stdout.decode("utf-8", "replace")


def norm(t):
    """Only whitespace and typographic quotes are ignored; every letter, digit and sign must match."""
    for a, b in (("’", "'"), ("‘", "'"), ("“", '"'), ("”", '"'), ("„", '"'), ("″", '"')):
        t = t.replace(a, b)
    return re.sub(r"\s+", "", t.replace("​", ""))


def plain(h):
    h = re.sub(r"(?s)<(script|style|sup)\b.*?</\1>", "", h)
    return norm(html.unescape(re.sub(r"<[^>]+>", "", h)))


books = re.findall(r"/content/([^/\"<]+)", fetch(K + "/catalog/v2/entries?count=-1"))
bad = n = 0; cache = {}
for c in json.load(open(os.path.join(R, "config", "quickcards.json"), encoding="utf-8"))["cards"]:
    for lang in ("cs", "en"):
        for ln in c[lang]["lines"]:
            if "t" not in ln:
                continue
            s = c[lang]["sources"][ln["s"]]
            key = s["name"]
            if key not in cache:
                u = s.get("url") or f"{K}/content/{next(b for b in books if b.startswith(s['zim']))}/{urllib.parse.quote(s['path'])}"
                try:
                    cache[key] = plain(fetch(u))
                except Exception as e:
                    cache[key] = ""; print(f"CAN'T READ {key}: {e}")
            for t in ln["t"]:
                n += 1
                if norm(re.sub(r"\s*\[[^\]]*\]", "", t)) not in cache[key]:
                    bad += 1; print(f"DIFFERENT {c['id']}/{lang} [{key}]: {t}")
print(f"{n} passages, {len(cache)} sources, {bad} different")
sys.exit(1 if bad else 0)
