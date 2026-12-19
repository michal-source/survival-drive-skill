#!/usr/bin/env python3
"""build-index.py ZIM --mode light|full [--data DIR] [--threads 3] [--limit N]

Build the semantic index for one content file (spec §5.1):
  light: one vector per article (title + first paragraph, ~80 words)
  full:  one vector per passage (~200 words, split at headings)

Output: DATA/index/<zim stem>/ (built in DATA/staging/index-<stem>/, renamed into place when done)
  meta.json      zim file, zim uuid, mode, model sha256, dims, count, build time
  vectors.i8     N x 384 int8 (normalised * 127) — precise re-scoring
  vectors.b1     N x 48 bytes (sign bits) — fast first pass, held in RAM by the app
  docs.tsv       one line per vector: path \t title \t section
Resumable: work is saved in chunks of 2,000 entries; a restart skips finished chunks.
Embeddings come from a private llama-server (127.0.0.1:18090) with multilingual-e5-small.
"""
import argparse, hashlib, html, itertools, json, os, re, shutil, signal, subprocess, sys, time, urllib.error, urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
try:
    import numpy as np
    from libzim.reader import Archive
except ImportError:   # use the pinned venv (numpy + libzim)
    py = os.path.join(REPO, "vendor", "pyenv", "bin", "python")
    os.execv(py, [py, *sys.argv])

sys.path.insert(0, os.path.join(REPO, "bin"))
from sdlib import conf, now, write_json  # noqa: E402
sys.path.insert(0, os.path.join(REPO, "app"))
from zimtext import parse, words  # noqa: E402

EMB_PORT = 18090
CHUNK = 2000
LIGHT_WORDS, FULL_WORDS = 80, 150
def passages(title, secs, mode):
    """[(section, text)] to embed for one article."""
    if mode == "light":
        first = " ".join(secs[0][1]) if secs else ""
        return [("", words(f"{title}. {first}", LIGHT_WORDS))] if first else []
    out = []
    for h, ps in secs:
        cur = []
        for p in ps:
            cur += p.split()
            while len(cur) >= FULL_WORDS:
                out.append((h, " ".join(cur[:FULL_WORDS]))); cur = cur[FULL_WORDS - 25:]  # 25-word overlap
        if len(cur) > 25:
            out.append((h, " ".join(cur)))
    return [(h, f"{title} — {h}: {t}" if h else f"{title}: {t}") for h, t in out]


MAX_CHARS = 1000   # e5 accepts max 512 tokens; ~1000 chars stays under it even for Czech


def _post(texts):
    body = json.dumps({"input": [f"passage: {t}" for t in texts]}).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{EMB_PORT}/v1/embeddings", body,
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return np.array([d["embedding"] for d in json.load(r)["data"]], dtype=np.float32)


def embed(texts):
    # lone surrogates (e.g. from a stray &#xD83D; entity) break the server's JSON parser,
    # so replace anything that is not valid UTF-8
    texts = [t[:MAX_CHARS].encode("utf-8", "replace").decode("utf-8") for t in texts]
    for attempt in range(10):
        try:
            v = _post(texts)
            break
        except urllib.error.HTTPError as e:
            # some passage is rejected (over 512 tokens: 500 "too large"; other cases: 400).
            # Embed one by one, shortening the offenders; a passage that is still refused gets
            # a zero vector (never matches a query) so one bad passage can't stop the build.
            print(f"  embed batch refused ({e.code}: {e.read()[:200]!r}); one by one", flush=True)
            rows = []
            for t in texts:
                while True:
                    try:
                        rows.append(_post([t])[0]); break
                    except urllib.error.HTTPError as e1:
                        if len(t) < 20:
                            print(f"  skipped passage ({e1.code}): {t[:80]!r}", flush=True)
                            rows.append(None); break
                        t = t[:int(len(t) * 0.7)]
            dim = next((len(r) for r in rows if r is not None), 384)
            v = np.array([r if r is not None else np.zeros(dim, np.float32) for r in rows],
                         dtype=np.float32)
            break
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            time.sleep(3 * (attempt + 1))
    else:
        raise RuntimeError("embedding server not answering")
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)


def start_server(model, threads):
    srv = subprocess.Popen([os.path.join(REPO, "vendor", "llama", "llama-server"), "-m", model,
                            "--embedding", "--pooling", "mean", "-t", str(threads), "-tb", str(threads),
                            "-np", "1", "-c", "512", "-b", "512", "-ub", "512",
                            "--host", "127.0.0.1", "--port", str(EMB_PORT), "--log-disable"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{EMB_PORT}/health", timeout=2); return srv
        except Exception:
            time.sleep(1)
    srv.kill(); raise RuntimeError("embedding server did not start")


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("zim"); ap.add_argument("--mode", choices=["light", "full"], required=True)
    ap.add_argument("--data", default=conf().get("DATA_DIR", "/mnt/SURVIVAL_DATA"))
    ap.add_argument("--threads", type=int, default=3)
    ap.add_argument("--model", default=os.path.expanduser("~/survival-drive-work/models/e5.gguf"))
    ap.add_argument("--out", help="output folder (default DATA/index/<stem>)")
    ap.add_argument("--limit", type=int, default=0, help="stop after about N articles (tests)")
    a = ap.parse_args()

    zpath = a.zim if os.path.isabs(a.zim) else os.path.join(a.data, "zim", a.zim)
    stem = os.path.basename(zpath)[:-4]
    final = a.out or os.path.join(a.data, "index", f"{stem}.{a.mode}")
    stage = (os.path.join(os.path.dirname(os.path.abspath(final)), f".staging-{stem}.{a.mode}") if a.out
             else os.path.join(a.data, "staging", f"index-{stem}.{a.mode}"))   # same filesystem as final
    if os.path.exists(os.path.join(final, "meta.json")):
        print(f"index already built: {final}"); return 0
    os.makedirs(os.path.join(stage, "parts"), exist_ok=True)
    zim = Archive(zpath)
    print(f"{stem}: {zim.article_count} articles, {zim.entry_count} entries, mode {a.mode}", flush=True)

    model_sha_file = a.model + ".sha256"
    if not os.path.exists(model_sha_file):
        open(model_sha_file, "w").write(sha256(a.model))
    model_sha = open(model_sha_file).read().strip()

    srv = start_server(a.model, a.threads)
    signal.signal(signal.SIGTERM, lambda *_: (srv.terminate(), sys.exit(143)))
    t0, n_docs, n_seen = time.time(), 0, 0
    try:
        # iter_efficient reads clusters in file order (fast, deterministic), so chunk k is
        # always the same entries and a restart can skip finished chunks without reading them.
        n_entries = zim.entry_count
        nchunks = (n_entries + CHUNK - 1) // CHUNK
        it = iter(zim.iter_efficient())
        for c in range(nchunks):
            batch = list(itertools.islice(it, CHUNK))
            part = os.path.join(stage, "parts", f"{c:06d}.npz")
            if os.path.exists(part):
                continue
            docs, texts = [], []
            if a.limit and n_seen >= a.limit:
                break
            for e in batch:
                if e.is_redirect:
                    continue
                item = e.get_item()
                if not item.mimetype.startswith("text/html") or item.size < 400:
                    continue
                n_seen += 1
                for sec, txt in passages(e.title, parse(bytes(item.content)), a.mode):
                    docs.append("\t".join(x.replace("\t", " ") for x in (e.path, e.title, sec)).replace("\n", " "))
                    texts.append(txt)
            vecs = np.zeros((0, 384), dtype=np.float32)
            for b in range(0, len(texts), 64):
                vecs = np.vstack([vecs, embed(texts[b:b + 64])])
            tmp = part + ".tmp.npz"
            np.savez(tmp, i8=np.round(vecs * 127).astype(np.int8),
                     b1=np.packbits(vecs > 0, axis=1), docs=np.array(docs, dtype=object))
            os.replace(tmp, part)
            n_docs += len(docs)
            el = time.time() - t0
            print(f"  chunk {c+1}/{nchunks}: {n_docs} vectors, {el/60:.1f} min, "
                  f"eta {el/(c+1)*(nchunks-c-1)/3600:.1f} h (this run)", flush=True)
    finally:
        srv.terminate()

    # merge parts -> final files
    i8s, b1s, docs = [], [], []
    for n in sorted(os.listdir(os.path.join(stage, "parts"))):
        if n.endswith(".npz") and ".tmp" not in n:
            z = np.load(os.path.join(stage, "parts", n), allow_pickle=True)
            i8s.append(z["i8"]); b1s.append(z["b1"]); docs += list(z["docs"])
    i8 = np.vstack(i8s) if i8s else np.zeros((0, 384), np.int8)
    b1 = np.vstack(b1s) if b1s else np.zeros((0, 48), np.uint8)
    i8.tofile(os.path.join(stage, "vectors.i8")); b1.tofile(os.path.join(stage, "vectors.b1"))
    with open(os.path.join(stage, "docs.tsv"), "w") as f:
        f.write("\n".join(docs) + ("\n" if docs else ""))
    write_json(os.path.join(stage, "meta.json"), {
        "format": 1, "zim": os.path.basename(zpath), "zim_uuid": str(zim.uuid), "mode": a.mode,
        "model": os.path.basename(a.model), "model_sha256": model_sha, "dims": 384,
        "count": int(i8.shape[0]), "limit": a.limit or None, "built": now(),
        "build_seconds": round(time.time() - t0)})
    shutil.rmtree(os.path.join(stage, "parts"))
    os.makedirs(os.path.dirname(final), exist_ok=True)
    if os.path.exists(final):
        shutil.rmtree(final)
    os.replace(stage, final)
    if not a.out:   # drop indexes of older versions of the same book (same name, older date)
        book = stem.rsplit("_", 1)[0]
        for f in os.listdir(os.path.dirname(final)):
            if f.endswith(f".{a.mode}") and f != os.path.basename(final) and f[:-len(a.mode) - 1].rsplit("_", 1)[0] == book:
                shutil.rmtree(os.path.join(os.path.dirname(final), f)); print(f"removed old index {f}")
    print(f"done: {final} ({i8.shape[0]} vectors, {(i8.nbytes + b1.nbytes)/1e6:.0f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
