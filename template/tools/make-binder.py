#!/usr/bin/env python3
"""make-binder.py [--data DIR] [--kiwix URL]   The printable binder: binder/binder.html on the drive.

The emergency quick cards and the articles listed in config/binder.json, word for word from the collections on the
drive (no AI text), each with its source and licence, laid out for A4 paper. Opened from the start menu (/binder);
print it from the browser. Long articles keep their opening and the sections that say what to do; the rest stays in
the library. Articles whose collection isn't on the drive are left out and named at the end. Needs kiwix-serve
(the updating computer's runs on 127.0.0.1:8090). Rewrites the file only if its content changed.
"""
import argparse, html, json, os, re, sys, time, urllib.parse, urllib.request
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(R, "bin")); sys.path.insert(0, os.path.join(R, "app"))
from sdlib import conf, marker  # noqa: E402
from zimtext import parse  # noqa: E402
from cards import join  # noqa: E402

esc = lambda s: html.escape(s or "", quote=True)
CSS = """
body{font:11pt/1.45 Georgia,serif;max-width:46em;margin:2em auto;padding:0 1em;color:#111}
h1{font-size:22pt;margin:.2em 0}h2{font-size:15pt;border-bottom:2px solid #111;margin-top:1.6em}
h3{font-size:12.5pt;margin:1.2em 0 .2em}h4{font-size:11pt;margin:.8em 0 .1em}
.src{font:9pt/1.3 sans-serif;color:#444;margin:.1em 0 .5em}.note{font:10pt sans-serif;background:#eee;padding:.5em .8em}
.card{border:2px solid #b00;padding:.4em .9em;margin:1em 0}.card ol{padding-left:1.4em}.sos{font:bold 16pt sans-serif;color:#b00}
.toc{columns:2;font-size:10pt}.toc a{color:#111;text-decoration:none}.more{font:italic 9.5pt sans-serif;color:#444}
.noprint{font:11pt sans-serif;background:#ffd;padding:.6em;border:1px solid #cc9}
@media print{.noprint{display:none}article,.card{break-inside:auto}h2{break-before:page}h3{break-after:avoid}
 a{color:#111;text-decoration:none}body{margin:0;max-width:none}@page{size:A4;margin:16mm 14mm}}
"""


def get(url):
    with urllib.request.urlopen(url, timeout=60) as r:
        return r.read()


def stem_for(data, zim):
    man = json.load(open(os.path.join(data, "manifest.json")))["items"]
    for v in man.values():
        s = os.path.basename(v["file"])[:-4]
        if v["file"].endswith(".zim") and s.startswith(zim + "_"):
            return s, v
    return None, None


def article(kiwix, stem, path, keep, limit):
    """[(heading, [paragraphs])] word for word: the opening, then sections whose heading matches keep."""
    raw = get(f"{kiwix}/content/{stem}/{urllib.parse.quote(path)}")
    secs = parse(raw)
    out, n, cut = [], 0, False
    hat = re.compile(r"^(this article is about|not to be confused|see also:|for other uses|main article|\"?[^\"]{0,40}\"? redirects here)", re.I)
    secs = [(h, [p for p in ps if not hat.match(p)]) for h, ps in secs]
    for h, ps in secs:
        if h and keep and not re.search(keep, h, re.I):
            cut = True; continue
        take = []
        for p in ps:
            if n + len(p) > limit and (out or take):
                cut = True; break
            take.append(p); n += len(p)
        if take:
            out.append((h, take))
        if n >= limit:
            cut = True; break
    return out, cut


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=conf().get("DATA_DIR", "/mnt/SURVIVAL_DATA"))
    ap.add_argument("--kiwix", default="http://127.0.0.1:" + conf().get("KIWIX_PORT", "8090"))
    ap.add_argument("--config", default=os.path.join(R, "config"))
    a = ap.parse_args()
    if not marker(a.data):
        sys.exit(f"no survival drive at {a.data}")
    try:
        get(a.kiwix + "/")
    except OSError:
        sys.exit(f"kiwix-serve not reachable at {a.kiwix}: binder not made")
    cfg = json.load(open(os.path.join(a.config, "binder.json"), encoding="utf-8"))
    cards = json.load(open(os.path.join(a.config, "quickcards.json"), encoding="utf-8"))["cards"]
    body, toc, missing, count = [], [], [], 0

    # 1. the quick cards, both languages
    toc.append('<li><a href="#cards">Nouzové karty / Emergency quick cards</a></li>')
    body.append('<h2 id="cards">Nouzové karty / Emergency quick cards</h2><p class="sos">Tísňová linka 112 · ZZS 155</p>'
                '<p class="note">Doslovný text ze zdrojů. Slova v [hranatých závorkách] a nadpisy jsou doplněné. / '
                'Exact words of the sources; headings and words in [square brackets] are added.</p>')
    for c in cards:
        for lang in ("cs", "en"):
            k = c[lang]; count += 1
            h, inlist = [], False
            for ln in k["lines"]:                        # the same layout as the app's card page (app/cards.py)
                if "h" in ln:
                    h.append(("</ul>" if inlist else "") + f"<h4>{esc(ln['h'])}</h4>"); inlist = False
                else:
                    h.append(("" if inlist else "<ul>") + f"<li>{esc(join(ln['t']))} <small>[{chr(65 + ln['s'])}]</small></li>")
                    inlist = True
            h.append("</ul>" if inlist else "")
            srcs = "; ".join(f"[{chr(65 + i)}] {esc(s['name'])} ({esc(s.get('licence', ''))})" for i, s in enumerate(k["sources"]))
            body.append(f'<div class="card"><h3>{esc(k["title"])}</h3>{"".join(h)}<p class="src">{srcs}</p></div>')

    # 2. chapters of articles
    for ch in cfg["chapters"]:
        cid = "ch%d" % len(toc)
        toc.append(f'<li><a href="#{cid}">{esc(ch["title"])}</a></li>')
        body.append(f'<h2 id="{cid}">{esc(ch["title"])}</h2>')
        if ch.get("about"):
            body.append(f'<p class="note">{esc(ch["about"])}</p>')
        stem, item = stem_for(a.data, ch["zim"])
        if not stem:
            missing += [f'{t} ({ch["zim"]})' for t in ch["articles"]]
            body.append('<p class="more">Tato sbírka na disku není. / This collection is not on the drive.</p>')
            continue
        for path in ch["articles"]:
            try:
                secs, cut = article(a.kiwix, stem, path, ch.get("keep"), ch.get("limit", 6000))
            except OSError:
                secs, cut = [], False
            title = path.replace("_", " ")
            if not secs:
                missing.append(f"{title} ({ch['zim']})"); continue
            count += 1
            h = [f'<article><h3>{esc(title)}</h3><p class="src">{esc(item.get("name") or stem)}, {esc(stem.rsplit("_", 1)[1])} · '
                 f'{esc(item.get("licence") or "")} · {esc(ch.get("credit", ""))}</p>']
            for sh, ps in secs:
                if sh:
                    h.append(f"<h4>{esc(sh)}</h4>")
                h += [f"<p>{esc(p)}</p>" for p in ps]
            if cut:
                h.append('<p class="more">Zkráceno; celý článek je v knihovně na disku. / Shortened; the whole article is in the '
                         'library on the drive.</p>')
            body.append("".join(h) + "</article>")

    if missing:
        body.append('<h2>Chybí / Missing</h2><p class="note">Tyto články se na disku nenašly. / Not found on this drive.</p><ul>'
                    + "".join(f"<li>{esc(m)}</li>" for m in missing) + "</ul>")
    made = time.strftime("%Y-%m-%d")
    page = (f'<!DOCTYPE html><html lang="cs"><head><meta charset="utf-8"><title>Survival Drive – příručka k tisku / printable binder'
            f'</title><style>{CSS}</style></head><body>'
            f'<p class="noprint"><a href="/">← Menu</a> · Vytisknout: Ctrl+P (asi {max(1, count // 2)}–{count} stran A4). / '
            f'Print: Ctrl+P.</p>'
            f'<h1>Survival Drive</h1><p><b>Příručka k tisku / Printable binder</b> · {made}</p>'
            f'<p class="note">{esc(cfg["about"])}</p><ol class="toc">{"".join(toc)}</ol>'
            + "".join(body) +
            f'<p class="src">{esc(cfg["licence"])}</p></body></html>')
    out = os.path.join(a.data, "binder", "binder.html")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    old = open(out, encoding="utf-8").read() if os.path.exists(out) else ""
    if re.sub(r" · \d{4}-\d\d-\d\d</p>", "", old, count=1) == re.sub(r" · \d{4}-\d\d-\d\d</p>", "", page, count=1):
        print(f"binder up to date ({count} pieces)"); return 0
    with open(out + ".tmp", "w", encoding="utf-8") as f:
        f.write(page)
    os.replace(out + ".tmp", out)
    print(f"binder: {count} pieces ({len(cards) * 2} cards), {len(page) // 1024} KB -> binder/binder.html"
          + (f"; missing {len(missing)}: {', '.join(missing)}" if missing else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
