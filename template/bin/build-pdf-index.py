#!/usr/bin/env python3
"""build-pdf-index.py ZIM [--data DIR] [--threads 3] [--only REGEX] [--limit N] [--no-vectors]

Make the PDFs inside a content file searchable for the librarian (Kiwix's own search skips PDFs).
Reads every PDF with pdftotext, cuts it into passages of whole sentences (~140 words) and notes the page.

Output: DATA/index/<zim stem>.pdf/
  meta.json      like build-index.py, mode "pdf", plus pdfs / pages / pages_without_text / scans (list)
  vectors.i8, vectors.b1, docs.tsv    like build-index.py; docs.tsv: path \\t book title \\t page
  texts.db       SQLite: passages (id = line number in docs.tsv, text) + word search (FTS5).
                 The texts are kept here so the drive needs no PDF tools on other computers.
Scanned PDFs without a text layer can't be read: they are listed in meta.json ("scans").
Resumable: each finished PDF is saved; a restart continues after it.
Needs pdftotext (poppler-utils) on the machine that builds, not on the one that reads.
"""
import argparse, importlib.util, json, os, re, shutil, signal, sqlite3, subprocess, sys, tempfile, time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
try:
    import numpy as np
    from libzim.reader import Archive
except ImportError:   # use the pinned venv (numpy + libzim)
    py = os.path.join(REPO, "vendor", "pyenv", "bin", "python")
    os.execv(py, [py, *sys.argv])

sys.path.insert(0, os.path.join(REPO, "bin"))
from sdlib import conf, now, write_json  # noqa: E402
_s = importlib.util.spec_from_file_location("build_index", os.path.join(REPO, "bin", "build-index.py"))
bi = importlib.util.module_from_spec(_s); _s.loader.exec_module(bi)

TARGET, LIMIT = 140, 190      # words per passage: aim, hard limit
# common words of the languages the librarian answers in; text in other languages is left out
COMMON = {"en": set("the of and to in is for or with that be are this as on it by from not you your if".split()),
          "cs": set("a se v na je to že s z do o i k ve pro za by ale jako po jsou nebo při".split()),
          "de": set("der die und in den von zu das mit sich des auf für ist im dem nicht ein eine als".split())}


def pdf_pages(blob, tmp):
    """[text of page 1, page 2, ...]; [] if the file can't be read."""
    p = os.path.join(tmp, "x.pdf")
    with open(p, "wb") as f:
        f.write(blob)
    try:
        r = subprocess.run(["pdftotext", "-q", "-enc", "UTF-8", p, "-"], capture_output=True, timeout=300)
    except subprocess.TimeoutExpired:
        return []
    return r.stdout.decode("utf-8", "replace").split("\f")[:-1]


def clean(t):
    t = re.sub(r"[\x00-\x08\x0b-\x1f\x7f�­]", "", t)
    t = re.sub(r"(\w)[-‐]\n(?=[a-zà-ž])", r"\1", t)      # word split at a line end
    return re.sub(r"\s+", " ", t).strip()


def repeated_lines(pages):
    """Running headers and footers: short lines (digits ignored) on many pages."""
    n = {}
    for p in pages:
        ls = [x.strip() for x in p.split("\n") if x.strip()]
        for x in {re.sub(r"\d+", "#", y) for y in ls[:3] + ls[-3:] if len(y) < 90}:
            n[x] = n.get(x, 0) + 1
    return {x for x, c in n.items() if c >= max(5, len(pages) * 0.15)}


def useful(t):
    """False for contents pages, indexes, tables of numbers, broken text and other languages."""
    w = t.split()
    if len(w) < 12 or len(re.findall(r"\.{4,}|(?:\. ){4,}|_{4,}", t)) > 1:
        return False
    if sum(bool(re.fullmatch(r"[\"'(“]?[^\W\d_][\w'’/-]*[.,;:!?)\"”']*", x)) for x in w) < 0.65 * len(w):
        return False
    if sum(len(x.strip(".,;:()")) == 1 for x in w) > 0.3 * len(w):     # "l e t t e r s"
        return False
    low = [x.strip(".,;:!?()\"").lower() for x in w]
    return max(sum(x in c for x in low) for c in COMMON.values()) >= 0.1 * len(w)


def passages(pages):
    """[(page number, text)]: whole sentences, about TARGET words, a passage starts on its page."""
    skip = repeated_lines(pages)
    out, cur, page = [], [], 1
    def flush():
        nonlocal cur
        t = " ".join(cur)
        if useful(t):
            out.append((page, t))
        cur = []
    for no, raw in enumerate(pages, 1):
        lines = [x for x in raw.split("\n") if re.sub(r"\d+", "#", x.strip()) not in skip]
        # paragraphs: a blank line ends one; bullets and headings stay separate sentences
        for para in re.split(r"\n\s*\n", "\n".join(lines)):
            t = clean(para)
            if not t or re.fullmatch(r"[\divxlc\s.–-]+", t):      # page numbers
                continue
            for s in re.split(r"(?<=[.!?])\s+(?=[\"“(]?[A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ0-9•])", t):
                ws = s.split()
                while ws:
                    n = sum(len(x.split()) for x in cur)
                    if not cur:
                        page = no
                    if n and n + len(ws) > LIMIT:
                        flush(); continue
                    cur.append(" ".join(ws[:LIMIT])); ws = ws[LIMIT:]
                    if n + len(cur[-1].split()) >= TARGET:
                        flush()
    flush()
    return out


def titles(zim):
    """PDF path -> book title, from the list in "zimgit" collections (database.js)."""
    try:
        t = bytes(zim.get_entry_by_path("database.js").get_item().content).decode("utf-8", "replace")
    except Exception:
        return {}
    out = {}
    for m in re.finditer(r"'ti': (['\"])(.*?)\1, 'dsc'.*?'fp': \[(.*?)\]", t):
        for f in re.findall(r"['\"](.*?)['\"]", m.group(3)):
            out[os.path.basename(f)] = m.group(2).replace("_", " ").replace("-", " ").strip()
    return out


def title_of(path, entry_title, known, blob_path):
    base = os.path.basename(path)
    if base in known:
        return known[base]
    if entry_title and entry_title != "null" and not entry_title.lower().endswith(".pdf"):
        return re.sub(r"\.\d+$", "", entry_title)      # "College Algebra.12"
    try:
        r = subprocess.run(["pdfinfo", "-enc", "UTF-8", blob_path], capture_output=True, timeout=30).stdout.decode("utf-8", "replace")
        t = re.search(r"^Title:\s+(.+)$", r, re.M)
        t = clean(t.group(1)) if t else ""
        if len(t) > 7 and " " in t and not re.search(r"\.(pdf|doc\w?|indd|qxd|pub|p65|fm|ai)\b|^microsoft|untitled|^layout", t, re.I):
            return t[:150]
    except subprocess.TimeoutExpired:
        pass
    return re.sub(r"[_-]+", " ", re.sub(r"\.pdf$", "", base, flags=re.I)).strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("zim")
    ap.add_argument("--data", default=conf().get("DATA_DIR", "/mnt/SURVIVAL_DATA"))
    ap.add_argument("--threads", type=int, default=3)
    ap.add_argument("--model", default=os.path.expanduser("~/survival-drive-work/models/e5.gguf"))
    ap.add_argument("--only", help="only PDFs whose path matches")
    ap.add_argument("--limit", type=int, default=0, help="stop after N PDFs (tests)")
    ap.add_argument("--no-vectors", action="store_true", help="word search only (very large collections)")
    ap.add_argument("--out"); ap.add_argument("--port", type=int, default=bi.EMB_PORT)
    a = ap.parse_args()
    bi.EMB_PORT = a.port
    if not shutil.which("pdftotext"):
        sys.exit("pdftotext is missing (package poppler-utils)")

    zpath = a.zim if os.path.isabs(a.zim) else os.path.join(a.data, "zim", a.zim)
    stem = os.path.basename(zpath)[:-4]
    final = a.out or os.path.join(a.data, "index", f"{stem}.pdf")
    stage = final + ".staging" if a.out else os.path.join(a.data, "staging", f"index-{stem}.pdf")
    if os.path.exists(os.path.join(final, "meta.json")):
        print(f"index already built: {final}"); return 0
    zim = Archive(zpath)
    os.makedirs(stage, exist_ok=True)
    db = sqlite3.connect(os.path.join(stage, "work.db"))
    db.executescript("""create table if not exists pdf(path text primary key, title text, pages int, textless int, n int);
                        create table if not exists p(id integer primary key, path text, title text, page int, text text, v blob);""")
    done = {r[0] for r in db.execute("select path from pdf")}
    known = titles(zim)
    srv = None if a.no_vectors else bi.start_server(a.model, a.threads)
    signal.signal(signal.SIGTERM, lambda *_: (srv and srv.terminate(), sys.exit(143)))
    t0, seen, total = time.time(), 0, 0
    try:
        with tempfile.TemporaryDirectory() as tmp:
            for e in zim.iter_efficient():
                if e.is_redirect:
                    continue
                item = e.get_item()
                if not item.mimetype.startswith("application/pdf") or (a.only and not re.search(a.only, e.path)):
                    continue
                seen += 1
                if a.limit and seen > a.limit:
                    break
                if e.path in done:
                    continue
                pages = pdf_pages(bytes(item.content), tmp)
                title = title_of(e.path, e.title, known, os.path.join(tmp, "x.pdf")).replace("\t", " ")
                ps = passages(pages)
                vecs = []
                if srv:
                    for b in range(0, len(ps), 64):
                        vecs.append(bi.embed([f"{title}: {t}" for _, t in ps[b:b + 64]]))
                vecs = np.vstack(vecs) if vecs else np.zeros((len(ps), 384), np.float32)
                with db:
                    db.executemany("insert into p(path,title,page,text,v) values(?,?,?,?,?)",
                                   [(e.path, title, pg, t, np.round(v * 127).astype(np.int8).tobytes())
                                    for (pg, t), v in zip(ps, vecs)])
                    db.execute("insert into pdf values(?,?,?,?,?)",
                               (e.path, title, len(pages), sum(len(x.split()) < 20 for x in pages), len(ps)))
                total += len(ps)
                print(f"  {seen}: {title[:70]}: {len(pages)} pages, {len(ps)} passages, {(time.time()-t0)/60:.1f} min", flush=True)
    finally:
        if srv:
            srv.terminate()

    # final files; ids run from 0 = line in docs.tsv = row in the vector files
    for f in ("texts.db", "texts.db-journal"):
        if os.path.exists(os.path.join(stage, f)):
            os.remove(os.path.join(stage, f))
    out = sqlite3.connect(os.path.join(stage, "texts.db"))
    out.executescript("""create table p(id integer primary key, path text, title text, page int, text text);
        create virtual table fts using fts5(title, text, content='p', content_rowid='id', tokenize='porter unicode61 remove_diacritics 2');""")
    n = 0
    with open(os.path.join(stage, "docs.tsv"), "w") as fd, open(os.path.join(stage, "vectors.i8"), "wb") as f8, \
            open(os.path.join(stage, "vectors.b1"), "wb") as f1, out:
        for path, title, page, text, v in db.execute("select path,title,page,text,v from p order by id"):
            out.execute("insert into p values(?,?,?,?,?)", (n, path, title, page, text))
            fd.write(f"{path}\t{title}\t{page}\n")
            if not a.no_vectors:
                f8.write(v); f1.write(np.packbits(np.frombuffer(v, np.int8) > 0).tobytes())
            n += 1
        out.execute("insert into fts(fts) values('rebuild')")
        out.execute("insert into fts(fts) values('optimize')")
    out.execute("vacuum"); out.close()
    npdf, pages, textless = db.execute("select count(*), coalesce(sum(pages),0), coalesce(sum(textless),0) from pdf").fetchone()
    scans = [r[0] for r in db.execute("select path from pdf where n=0 or textless > 0.6*pages order by path")]
    db.close(); os.remove(os.path.join(stage, "work.db"))
    write_json(os.path.join(stage, "meta.json"), {
        "format": 1, "zim": os.path.basename(zpath), "zim_uuid": str(zim.uuid), "mode": "pdf",
        "model": None if a.no_vectors else os.path.basename(a.model), "dims": 384, "count": n, "vectors": not a.no_vectors,
        "pdfs": npdf, "pages": pages, "pages_without_text": textless, "scans": scans, "limit": a.limit or None,
        "built": now(), "build_seconds": round(time.time() - t0)})
    os.makedirs(os.path.dirname(final), exist_ok=True)
    if os.path.exists(final):
        shutil.rmtree(final)
    os.replace(stage, final)
    if not a.out:      # drop the index of an older version of the same book
        book = stem.rsplit("_", 1)[0]
        for f in os.listdir(os.path.dirname(final)):
            if f.endswith(".pdf") and f != os.path.basename(final) and f[:-4].rsplit("_", 1)[0] == book:
                shutil.rmtree(os.path.join(os.path.dirname(final), f)); print(f"removed old index {f}")
    print(f"done: {final}: {n} passages from {npdf} PDFs; {len(scans)} PDFs without readable text")
    return 0


if __name__ == "__main__":
    sys.exit(main())
