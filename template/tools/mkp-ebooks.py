#!/usr/bin/env python3
"""Free e-books of the Municipal Library of Prague (Městská knihovna v Praze, MKP) as one Kiwix collection.

  mkp-ebooks.py harvest   list every e-book through the library's published OAI-PMH feed (set "ebook")
  mkp-ebooks.py fetch     download each book's HTML and EPUB (resumable, paced, under the rate cap)
  mkp-ebooks.py licences  read each book's own terms page and sort books into keep / leave out
  mkp-ebooks.py build     write the ZIM (books, EPUB downloads, index by author, licence page)

Work files: <data>/staging/mkp-ebooks/. The records carry no licence field, so the book's own citation
page decides: kept are public-domain texts and Creative Commons non-commercial editions; anything else is
left out and listed in licences.json.
"""
import argparse, html, json, os, re, sys, time, unicodedata, urllib.parse, urllib.request
import xml.etree.ElementTree as ET

OAI = "http://web2.mlp.cz/cgi/oai"
UA = "survival-drive/1.0 (offline household library; harvests the published OAI-PMH e-book set)"
M = "{http://www.loc.gov/MARC21/slim}"
RATE = 2_000_000          # bytes/s, = 16 Mbit/s: under the drive's 20 Mbit/s cap
PAUSE = 0.5               # seconds between requests


def get(url, timeout=120):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:
            if attempt == 3 or getattr(e, "code", 0) == 404:
                raise
            time.sleep(10 * (attempt + 1))


def sub(df, code):
    return [x.text or "" for x in df.findall(f"{M}subfield") if x.get("code") == code]


def died(d):
    """'1890-1938' -> 1938; living or unknown -> None."""
    m = re.search(r"-\s*(\d{4})", " ".join(d))
    return int(m.group(1)) if m else None


def record(rec):
    """MARC21 record -> {id, title, author, year, about, files{ext: url}}."""
    mr = rec.find(f".//{M}record")
    if mr is None:
        return None
    ctl = {c.get("tag"): c.text for c in mr.findall(f"{M}controlfield")}
    out = {"id": ctl.get("001", "").strip(), "title": "", "author": "", "year": "", "about": "", "files": {},
           "people": []}       # [name, died (year or None), role]: author (100) and others (700: translator...)
    for df in mr.findall(f"{M}datafield"):
        t = df.get("tag")
        if t == "245":
            out["title"] = " ".join(sub(df, "a") + sub(df, "b")).strip(" /:;,.")
        elif t == "100" and not out["author"]:
            out["author"] = " ".join(sub(df, "a")).strip(" ,.")
            out["people"].append([out["author"], died(sub(df, "d")), "author"])
        elif t == "700":
            out["people"].append([" ".join(sub(df, "a")).strip(" ,."), died(sub(df, "d")),
                                  " ".join(sub(df, "4") + sub(df, "e")).strip() or "?"])
        elif t == "260":
            out["year"] = "".join(re.findall(r"\d{4}", " ".join(sub(df, "c")))[:1])
        elif t == "520" and not out["about"]:
            out["about"] = " ".join(sub(df, "a")).strip()
        elif t == "856":
            for u in sub(df, "u"):
                m = re.search(r"/koweb/[\d/]+/[^/]+\.(\w+)$", u)
                if m:
                    out["files"][m.group(1).lower()] = u.replace("http://", "https://")
    return out if out["id"] and out["files"] else None


def harvest(work):
    url, recs = f"{OAI}?verb=ListRecords&set=ebook&metadataPrefix=marc21", []
    while url:
        root = ET.fromstring(get(url))
        for rec in root.iter("{http://www.openarchives.org/OAI/2.0/}record"):
            hdr = rec.find("{http://www.openarchives.org/OAI/2.0/}header")
            if hdr is not None and hdr.get("status") == "deleted":
                continue
            r = record(rec)
            if r:
                recs.append(r)
        tok = root.find(".//{http://www.openarchives.org/OAI/2.0/}resumptionToken")
        url = f"{OAI}?verb=ListRecords&resumptionToken={urllib.parse.quote(tok.text)}" if tok is not None and tok.text else None
        print(f"  {len(recs)} records" + (f" of {tok.get('completeListSize')}" if tok is not None else ""), flush=True)
        time.sleep(PAUSE)
    recs = list({r["id"]: r for r in recs}.values())
    json.dump(recs, open(os.path.join(work, "records.json"), "w"), ensure_ascii=False, indent=0)
    print(f"harvested {len(recs)} e-books; {sum('html' in r['files'] for r in recs)} with HTML, "
          f"{sum('epub' in r['files'] for r in recs)} with EPUB")


def fetch(work):
    recs = json.load(open(os.path.join(work, "records.json")))
    fdir = os.path.join(work, "files"); os.makedirs(fdir, exist_ok=True)
    done = got = 0; t0 = time.time(); fails = []
    for i, r in enumerate(recs):
        for ext in ("html", "epub"):
            u = r["files"].get(ext)
            p = os.path.join(fdir, f"{r['id']}.{ext}")
            if not u or os.path.exists(p):
                continue
            try:
                b = get(u)
            except Exception as e:
                fails.append((r["id"], ext, str(e)[:80])); continue
            with open(p + ".part", "wb") as f:
                f.write(b)
            os.replace(p + ".part", p)
            got += len(b)
            wait = got / RATE - (time.time() - t0)        # stay under the rate
            time.sleep(max(PAUSE, wait))
        done += 1
        if done % 100 == 0:
            print(f"  {done}/{len(recs)} books, {got/1e9:.2f} GB this run, {len(fails)} failed", flush=True)
    json.dump(fails, open(os.path.join(work, "fetch-failed.json"), "w"))
    print(f"fetched: {len(recs)} books checked, {got/1e9:.2f} GB downloaded, {len(fails)} files failed")


def epub_html(path):
    """The book's chapters as one HTML body, in reading order (spine), from an EPUB."""
    import zipfile, posixpath
    z = zipfile.ZipFile(path)
    cont = z.read("META-INF/container.xml").decode("utf-8", "replace")
    opf = re.search(r'full-path="([^"]+)"', cont).group(1)
    o = z.read(opf).decode("utf-8", "replace")
    man = dict(re.findall(r'<item\b[^>]*?id="([^"]+)"[^>]*?href="([^"]+)"', o))
    man.update({i: h for h, i in re.findall(r'<item\b[^>]*?href="([^"]+)"[^>]*?id="([^"]+)"', o)})
    parts = []
    for idref in re.findall(r'<itemref\b[^>]*?idref="([^"]+)"', o):
        href = man.get(idref)
        if not href or not re.search(r"\.x?html?$", href, re.I):
            continue
        h = decode(z.read(posixpath.normpath(posixpath.join(posixpath.dirname(opf), urllib.parse.unquote(href)))))
        m = re.search(r"<body[^>]*>(.*)</body>", h, re.S | re.I)
        parts.append(m.group(1) if m else h)
    return "<body>" + "\n<hr>\n".join(parts) + "</body>"


def decode(raw):
    """Older HTML versions are in windows-1250 (Czech), newer in UTF-8: trust the page's own charset."""
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    m = re.search(rb'charset=["\']?([\w-]+)', raw[:3000], re.I)
    enc = m.group(1).decode().lower() if m else ""
    for e in ([enc] if enc else []) + ["utf-8", "cp1250"]:
        try:
            return raw.decode({"windows-1250": "cp1250", "iso-8859-2": "iso-8859-2"}.get(e, e))
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", "replace")


def book_html(fdir, bid):
    """HTML of a book: the library's HTML version if there is one, else built from its EPUB."""
    p = os.path.join(fdir, f"{bid}.html")
    if os.path.exists(p):
        return decode(open(p, "rb").read())
    e = os.path.join(fdir, f"{bid}.epub")
    if os.path.exists(e):
        try:
            return epub_html(e)
        except Exception:
            return None
    return None


def text_of(h):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", h)).split())


def fold(t):
    return "".join(c for c in unicodedata.normalize("NFKD", t.lower()) if not unicodedata.combining(c))


def terms(h):
    """The book's own citation page: the paragraph that names copyright or a licence."""
    t = text_of(h)
    m = re.search(r"[^.]{0,300}(autorsk\w+ pr[aá]v|Creative Commons|licenc|v[sš]echna pr[aá]va|copyright)[^.]{0,400}\.?"
                  r"(?:[^.]{0,400}\.){0,3}", t, re.I)
    return m.group(0).strip() if m else ""


def classify(t):
    f = fold(t)
    if not f:
        return "unknown"
    if re.search(r"\bje vazan\w* autorskymi pravy|chranen\w* autorskym pravem", f):
        return "copyrighted"    # free to download and read, not to pass on: left out
    if re.search(r"vsechna prava vyhrazena|pouze pro osobni|nesmi byt (dale )?(sireno|rozsirovano|kopirovano)|bez (pisemneho )?svoleni", f):
        return "restricted"
    nc = "nevyuzivejte dilo komercne" in f or "noncommercial" in f or "non-commercial" in f or "neuzivejte dilo komercne" in f
    nd = "nezasahujte do dila" in f or "noderivs" in f or "no derivatives" in f
    if "creative commons" in f and nd:
        return "cc-nd"         # sharing allowed, changes not: kept (we change nothing in the text)
    if "creative commons" in f:
        return "cc-nc" if nc else "cc"
    if re.search(r"neni vazan\w* autorskymi pravy|volne dilo|uplynul\w* doba ochrany", f):
        return "public-domain"
    return "unknown"


KEEP = {"public-domain", "public-domain-by-date", "cc", "cc-nc", "cc-nd"}


def old_enough(r):
    """No terms page (the oldest MKP editions): free only if every named person (author, translator,
    illustrator...) died 71+ years ago; Czech copyright lasts 70 years after the end of the year of death."""
    ppl = r.get("people") or []
    limit = time.localtime().tm_year - 71
    return bool(ppl) and any(p[2] == "author" for p in ppl) and all(p[1] and p[1] <= limit for p in ppl)


def licences(work):
    recs = json.load(open(os.path.join(work, "records.json")))
    fdir = os.path.join(work, "files"); res = {}
    for r in recs:
        h = book_html(fdir, r["id"])
        if h is None:
            res[r["id"]] = {"class": "missing", "terms": ""}; continue
        t = terms(h)
        e = os.path.join(fdir, f"{r['id']}.epub")
        if classify(t) == "unknown" and os.path.exists(os.path.join(fdir, f"{r['id']}.html")) and os.path.exists(e):
            try:                       # the oldest HTML versions (Word exports) lack the citation page; the EPUB has it
                t = terms(epub_html(e)) or t
            except Exception:
                pass
        cls = classify(t)
        if cls == "unknown" and old_enough(r):
            cls = "public-domain-by-date"
        res[r["id"]] = {"class": cls, "terms": t[:900]}
    json.dump(res, open(os.path.join(work, "licences.json"), "w"), ensure_ascii=False, indent=1)
    from collections import Counter
    c = Counter(v["class"] for v in res.values())
    print("licences:", dict(c.most_common()), "| kept:", sum(c[k] for k in KEEP))


def slug(s):
    s = re.sub(r"[^a-z0-9]+", "-", fold(s)).strip("-")
    return s[:80] or "kniha"


PAGE = """<!DOCTYPE html><html lang="cs"><head><meta charset="utf-8"><title>{t}</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><style>
body{{font-family:Georgia,serif;max-width:46em;margin:auto;padding:1em;line-height:1.5}}
.nav{{font-family:sans-serif;font-size:.9em;background:#f3f0e8;padding:.6em;border-radius:4px}}
a{{color:#245}}</style></head><body>{b}</body></html>"""


def body_of(h):
    m = re.search(r"<body[^>]*>(.*)</body>", h, re.S | re.I)
    b = m.group(1) if m else h
    b = re.sub(r"<script.*?</script>", "", b, flags=re.S | re.I)
    return re.sub(r'<img[^>]*src="(?!data:)[^"]*"[^>]*>', "", b)      # pictures are not in the collection


def build(work, out):
    from libzim.writer import Creator, Item, StringProvider, FileProvider, Hint
    recs = json.load(open(os.path.join(work, "records.json")))
    lic = json.load(open(os.path.join(work, "licences.json")))
    fdir = os.path.join(work, "files")
    keep = [r for r in recs if lic.get(r["id"], {}).get("class") in KEEP]
    keep.sort(key=lambda r: (fold(r["author"] or "~"), fold(r["title"])))

    class Page(Item):
        def __init__(s, path, title, content, mime="text/html", front=True, fileprov=None):
            s.p, s.t, s.c, s.m, s.f, s.fp = path, title, content, mime, front, fileprov
        def get_path(s): return s.p
        def get_title(s): return s.t
        def get_mimetype(s): return s.m
        def get_contentprovider(s): return FileProvider(s.fp) if s.fp else StringProvider(s.c)
        def get_hints(s): return {Hint.FRONT_ARTICLE: s.f, Hint.COMPRESS: s.m.startswith("text")}

    names = {}
    for r in keep:
        n = slug(f"{r['author']} {r['title']}")
        names[r["id"]] = n if n not in names.values() else f"{n}-{r['id']}"
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with Creator(out).config_indexing(True, "ces").config_clustersize(2048 * 1024) as c:
        c.set_mainpath("index.html")
        for k, v in {"Name": "mkp-eknihy_cs", "Title": "E-knihy Městské knihovny v Praze",
                     "Description": "Volně šiřitelné e-knihy Městské knihovny v Praze: česká a světová beletrie",
                     "Language": "ces", "Creator": "Městská knihovna v Praze", "Publisher": "survival-drive",
                     "Date": time.strftime("%Y-%m-%d"), "Tags": "_category:books;literature;czech",
                     "Source": "https://www.mlp.cz/cz/o-knihovne/sluzby/e-zdroje/e-knihy"}.items():
            c.add_metadata(k, v)
        try:
            import base64
            png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")
            c.add_illustration(48, png)
        except Exception:
            pass
        rows, cur = [], None
        for r in keep:
            n, a = names[r["id"]], r["author"] or "Bez autora"
            if a != cur:
                rows.append(f"<h2>{html.escape(a)}</h2>"); cur = a
            rows.append(f'<p><a href="{n}.html">{html.escape(r["title"])}</a>'
                        + (f" ({r['year']})" if r["year"] else "") + "</p>")
            h = book_html(fdir, r["id"]) or ""
            epub = os.path.join(fdir, f"{r['id']}.epub")
            nav = (f'<p class="nav"><a href="index.html">Všechny e-knihy</a>'
                   + (f' · <a href="epub/{n}.epub">Stáhnout pro čtečku (EPUB)</a>' if os.path.exists(epub) else "")
                   + ' · Vydala Městská knihovna v Praze · <a href="licence.html">podmínky užití</a></p>')
            title = f"{r['title']} ({r['author']})" if r["author"] else r["title"]
            c.add_item(Page(f"{n}.html", title, PAGE.format(t=html.escape(title), b=nav + body_of(h))))
            if os.path.exists(epub):
                c.add_item(Page(f"epub/{n}.epub", title + " (EPUB)", None, "application/epub+zip", False, epub))
        intro = ("<h1>E-knihy Městské knihovny v Praze</h1><p>{n} e-knih, které knihovna nabízí zdarma a které je "
                 "podle jejich vlastní citační stránky dovoleno volně šířit. Ke každé je i soubor EPUB pro čtečku.</p>"
                 '<p><a href="licence.html">Podmínky užití</a></p>').format(n=len(keep))
        c.add_item(Page("index.html", "E-knihy Městské knihovny v Praze", PAGE.format(t="E-knihy MKP", b=intro + "".join(rows))))
        c.add_item(Page("licence.html", "Podmínky užití", PAGE.format(t="Podmínky užití", b=(
            "<h1>Podmínky užití</h1><p>E-knihy vydala Městská knihovna v Praze (www.mlp.cz). Podmínky platí podle "
            "citační stránky každé knihy, která je na jejím začátku. U knih ve vydání knihovny obvykle: text díla "
            "není vázán autorskými právy; vydání (obálka, citační stránka, grafická úprava) podléhá licenci Creative "
            "Commons Uveďte autora – Nevyužívejte dílo komerčně – Zachovejte licenci 3.0 Česko.</p>"
            "<p>Tato sbírka obsahuje jen knihy, jejichž citační stránka volné nekomerční šíření dovoluje. "
            "Nic se v nich neměnilo, jen byly vynechány obrázky. Nesmí se prodávat.</p>"))))
    print(f"built {out}: {len(keep)} books ({os.path.getsize(out)/1e9:.2f} GB)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["harvest", "fetch", "licences", "build"])
    ap.add_argument("--data", default="/mnt/SURVIVAL_DATA")
    ap.add_argument("--out", help="ZIM path for build (default <data>/staging/mkp-eknihy_cs_<YYYY-MM>.zim)")
    a = ap.parse_args()
    work = os.path.join(a.data, "staging", "mkp-ebooks"); os.makedirs(work, exist_ok=True)
    {"harvest": harvest, "fetch": fetch, "licences": licences,
     "build": lambda w: build(w, a.out or os.path.join(a.data, "staging", f"mkp-eknihy_cs_{time.strftime('%Y-%m')}.zim"))}[a.step](work)
