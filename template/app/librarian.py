"""Librarian core (spec §5.1–5.2): pick areas, find articles, find sections, answer with citations.

Talks only to local services on 127.0.0.1: kiwix-serve (content + word search), llama-server
(tier 0 model) and a second llama-server in embedding mode (multilingual-e5-small).
Needs numpy (vendored with portable Python on the drive).
"""
import json, os, re, time, unicodedata, urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
import numpy as np
from zimtext import sections_text

K_RRF = 60
POP = np.array([bin(i).count("1") for i in range(256)], dtype=np.uint8)


def http_json(url, body=None, timeout=300):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data, {"Content-Type": "application/json"} if data else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def http_get(url, timeout=60):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read()


CITE = re.compile(r"\[(\d+(?:\s*[,–-]\s*\d+)*)\]")


def clean_answer(text, n_sources, truncated=False, max_sentences=8):
    """Make a small model's answer safe to show:
    - citation numbers must name a real source (1..n_sources); a sentence whose citations were all
      invalid is an unsupported claim and is dropped;
    - repeated / near-duplicate sentences are dropped (small models loop);
    - a sentence cut off by the token limit is dropped; at most max_sentences are kept."""
    def fix_cite(m):
        nums = [int(x) for x in re.findall(r"\d+", m.group(1))]
        return "".join(f"[{x}]" for x in dict.fromkeys(nums) if 1 <= x <= n_sources)
    # split at sentence ends, and at citations between facts (small models often skip full stops):
    # "[1] Fact one [2] Fact two" (citation first) or "Fact one [1] Fact two [2]" (citation after)
    text = text.strip()
    cap = "A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ"
    at_cite = (rf"\s+(?=(?:\[\d+\])+\s+[{cap}])" if text.startswith("[")
               else rf"(?<=\])\s+(?=[{cap}])")
    parts = re.split(rf"(?<=[.!?])\s+|\n+|{at_cite}", text)
    if truncated and parts and not re.search(r"[.!?)\]]\s*$", parts[-1]):
        parts = parts[:-1]
    seen, out = [], []
    for p in parts:
        had = bool(CITE.search(p))
        p = re.sub(r"\s+([.,;:!?])", r"\1", CITE.sub(fix_cite, p)).strip()
        if had and not CITE.search(p):
            continue
        words = set(re.findall(r"\w+", CITE.sub("", p).lower()))
        if len(words) < 2 or any(len(words & w) / len(words | w) > 0.6 for w in seen):
            continue
        seen.append(words); out.append(p)
        if len(out) >= max_sentences:
            break
    return " ".join(out)


# ---------- Czech helpers ----------
CZ = re.compile(r"[ěščřžýáíéůúťďňó]")
STOP = set("""a aby aj ale ani ano asi az bez bude by byl byt ci co dela delat do doma jak jake jaka jaky jakou
je jeho jej jejich jen jeste ji jsem jsou k kam kde kdo kdy kdyz ke kolik ktera ktere ktery lze ma mam mame me
mi mit mne mohu muze muzu na nad nam nas ne nebo neco neni nez o od pak po pod podle pokud potrebuji pri pro proc
proti s se si tak take ten tento to toho tom tomu tu u uz v ve vam vas vice vsak z za ze
lecit leci lecba lecbe osetrit osetruje osetreni poznat pozna priznak priznaky projevuje projevy poskytnout funguje
pouzit zastavit slouzi znamena
the an and are at be can do does for from how in is it my of on or should what when which who why with you your
""".split())
ENDINGS = sorted("""ovani oveho ovemu ovych ovymi ovou ove ovy ova ech ich ych ami emi imi ymi eho emu ach atum
ete um em im ym am ou mi u y a e i o""".split(), key=len, reverse=True)


def fold(t):
    """Lower case without accents."""
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if not unicodedata.combining(c))


def stem(w):
    """Light stemmer: drop one case ending, keep at least 3 letters. Input is folded."""
    for e in ENDINGS:
        if w.endswith(e) and len(w) - len(e) >= 3:
            return w[:-len(e)]
    return w


def content_words(text):
    """Meaningful words of a question, original spelling, without stop words."""
    return [w for w in re.findall(r"\w+", text.lower()) if len(w) > 2 and fold(w) not in STOP]


def title_score(title, stems):
    """How well a title matches the question's word stems: 1.0 = same words, 0 = no use."""
    tw = [w for w in re.findall(r"\w+", fold(title)) if len(w) > 2 and w not in STOP]
    if not tw or not stems:
        return 0.0
    hit_t = sum(any(w.startswith(s) and len(w) - len(s) <= 4 for s in stems) for w in tw)
    hit_q = sum(any(w.startswith(s) and len(w) - len(s) <= 4 for w in tw) for s in stems)
    return (hit_t / len(tw)) * (hit_q / len(stems)) ** 0.5


def is_czech(q):
    """Czech, also when typed without accents."""
    return bool(CZ.search(q.lower())) or bool(set(re.findall(r"[a-z]+", q.lower())) & {
        "jak", "co", "kdy", "jake", "jaky", "jaka", "proc", "kolik", "kde", "delat", "pri", "mam", "muzu", "poznam"})


# ---------- health questions: quote, don't write ----------
MEDICAL = re.compile(r"\b(krvac|krev|rana\b|rany\b|ranu|zlomen|otrav|horeck|bolest|boli\b|infek|zanet|zachvat|bezvedom|"
                     r"davk|lek[uy]?\b|prask|porod|tehot|popal|omrz|upal|duse?n|dusi|kous[nl]|stipn|ustkn|priznak|nemoc|prvni pomoc|"
                     r"bleed|wound|fracture|poison|fever|pain\b|infect|seizure|dose|dosage|medicine|pregnan|burn|bite|sting|"
                     r"chok|symptom|disease|first aid|unconscious)")
INTENT = [  # (question pattern, headings that answer it); patterns are matched without accents
    (re.compile(r"davk|kolik .*(vzit|brat|uzit)|\bdos(e|age|ing)\b|how much"), re.compile(r"davk|\bdos(e|es|age|ing)\b|podavani|administration")),
    (re.compile(r"priznak|pozna|projev|vypada|symptom|\bsigns?\b|recogni|know if|tell if"),
     re.compile(r"priznak|projev|symptom|klinick|signs|presentation|recognition")),
    (re.compile(r"co (mam )?(delat|s tim)|pomoc|pomoz|osetr|leci|zastav|postup|what (do|should) i|treat|first aid|\bstop\b|help"),
     re.compile(r"prvni pomoc|osetren|lecb|terapi|postup|first aid|treatment|management|initial|prehospital"))]
OFFTOPIC = re.compile(r"morfolog|patogen|patofyz|epidemiolog|histor|etymolog|\bhistol|society|culture|research|other animals|"
                      r"pathophys|differential|diferencial|mechanism|cost|econom")
GENERIC = """maximum maximal daily dose dosage adult adults child children person people treat treatment symptom symptoms
  signs first severe what how much take maximalni denni davka davku dospely dospeleho dite deti clovek pacient priznaky lecba
  osetrit pomoc muzu vzit poznat kolik""".split()
SOURCES = re.compile(r"literatur|^zdroj|^odkaz|^reference|^external|^see also|^souvisej")


def whole_sentences(text, start, n):
    """About n words from word number start, extended back and forward to sentence ends. Marks what was cut."""
    w = text.split(); end = min(len(w), start + n)
    ends = [i + 1 for i, x in enumerate(w) if re.search(r"[.!?:;][\"”)\]]*$", x)]
    start = max([e for e in ends if e <= start], default=0) if start else 0
    later = [e for e in ends if e >= end]
    end = later[0] if later and later[0] - end < 60 else end
    return ("… " if start else "") + " ".join(w[start:end]) + (" …" if end < len(w) else "")


JUNK = re.compile(r"^(_categories|Kategorie:|Category:|Portál:|Portal:|Fórum:|Soubor:|File:|Procvičování:|Mikroskop:|Obrázek:|Uživatel:|Diskuse:|"
                  r"Nápověda:|Nástěnka:|Průvodce:|Šablona:|WikiSkripta:|User:|Template:|Help:|Talk:)")
MARKUP = re.compile(r"<!\[CDATA|</?(div|img|answer|question|card|span)\b|https?://\S+.*https?://", re.S)


class Index:
    """One semantic index folder (light or full) for one ZIM."""

    def __init__(self, folder):
        self.folder = folder
        self.meta = json.load(open(os.path.join(folder, "meta.json")))
        n = self.meta["count"]
        self.b1 = np.fromfile(os.path.join(folder, "vectors.b1"), dtype=np.uint8).reshape(n, 48)
        self.i8 = np.memmap(os.path.join(folder, "vectors.i8"), dtype=np.int8, mode="r", shape=(n, 384))
        self._docs = open(os.path.join(folder, "docs.tsv"), "rb").read().split(b"\n")
        self.full_in_ram = n <= 400_000          # small (full) indexes: exact search in RAM
        if self.full_in_ram:
            self.i8 = np.array(self.i8, dtype=np.float32) / 127.0

    def doc(self, i):
        p, t, s = self._docs[i].decode("utf-8", "replace").split("\t")
        return p, t, s

    def search(self, qv, k=20):
        if self.full_in_ram:
            sc = self.i8 @ qv
            top = np.argpartition(-sc, min(k, len(sc) - 1))[:k]
            return sorted(((float(sc[i]), int(i)) for i in top), reverse=True)
        # 1) Hamming distance on sign bits (in RAM), 2) asymmetric re-score of the best 2,000
        # on the bits, 3) exact int8 re-score of the best 100 (few disk reads).
        qb = np.packbits(qv > 0)
        ham = np.empty(len(self.b1), dtype=np.uint16)
        for s in range(0, len(self.b1), 500_000):
            ham[s:s + 500_000] = POP[self.b1[s:s + 500_000] ^ qb].sum(axis=1, dtype=np.uint16)
        c1 = np.argpartition(ham, min(2000, len(ham) - 1))[:2000]
        signs = np.unpackbits(self.b1[c1], axis=1).astype(np.float32) * 2 - 1
        c2 = c1[np.argsort(-(signs @ qv))[:100]]
        c2.sort()
        sc = (np.asarray(self.i8[c2], dtype=np.float32) / 127.0) @ qv
        order = np.argsort(-sc)[:k]
        return [(float(sc[j]), int(c2[j])) for j in order]


class Librarian:
    def __init__(self, data, kiwix="http://127.0.0.1:8090", llm="http://127.0.0.1:8082",
                 emb="http://127.0.0.1:8083", topics=None, log=print):
        self.data, self.kiwix, self.llm_url, self.emb_url, self.log = data, kiwix, llm, emb, log
        self.topics = json.load(open(topics or os.path.join(data, "index", "topics.json")))
        ct = os.path.join(os.path.dirname(topics or os.path.join(data, "index", "topics.json")), "cs-terms.json")
        self.cs_terms = json.load(open(ct))["terms"] if os.path.exists(ct) else {}
        self.reload()

    # ---------- drive state ----------
    def reload(self):
        man = json.load(open(os.path.join(self.data, "manifest.json")))["items"]
        self.books = {}          # item id -> {"stem", "title", "index": {mode: Index}, "notice"}
        for iid, v in man.items():
            if v["kind"] != "zim":
                continue
            stem = os.path.basename(v["file"])[:-4]
            b = {"stem": stem, "title": v["name"], "index": {}, "notice": None}
            for mode in ("light", "full"):
                folder = os.path.join(self.data, "index", f"{stem}.{mode}")
                stale = [f for f in os.listdir(os.path.join(self.data, "index"))
                         if f.endswith(f".{mode}") and f.rsplit("_", 1)[0] == stem.rsplit("_", 1)[0]
                         and f != f"{stem}.{mode}"] if os.path.isdir(os.path.join(self.data, "index")) else []
                meta = os.path.join(folder, "meta.json")
                if os.path.exists(meta):
                    if not json.load(open(meta))["count"]:
                        continue     # nothing to search (PDF or video collections): word search only
                    idx = Index(folder)
                    if idx.meta["zim"] != os.path.basename(v["file"]):
                        b["notice"] = f"{v['name']}: search index is for another version; using word search"
                    else:
                        b["index"][mode] = idx
                elif stale:
                    b["notice"] = f"{v['name']}: search index is for another version; using word search"
            self.books[iid] = b

    # ---------- local services ----------
    def embed(self, texts, kind):
        """e5 has a hard 512-token limit; Czech text can pass it within 1000 chars. On a rejected batch,
        embed one by one, cutting a text to 70% until the server accepts it (same as build-index.py)."""
        url = f"{self.emb_url}/v1/embeddings"
        try:
            d = http_json(url, {"input": [f"{kind}: {t[:1000]}" for t in texts]})["data"]
        except urllib.error.HTTPError:
            d = []
            for t in texts:
                t = t[:1000]
                while True:
                    try:
                        d += http_json(url, {"input": [f"{kind}: {t}"]})["data"]; break
                    except urllib.error.HTTPError:
                        if len(t) < 50:
                            raise
                        t = t[:int(len(t) * 0.7)]
        v = np.array([x["embedding"] for x in d], dtype=np.float32)
        return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)

    def emb_ok(self):
        try:
            http_get(f"{self.emb_url}/health", timeout=3); return True
        except Exception:
            return False

    def chat(self, system, user, max_tokens=400, temperature=0.2, **sampling):
        """sampling: extra llama-server options, e.g. repeat_penalty. self.last_finish = finish_reason."""
        d = http_json(f"{self.llm_url}/v1/chat/completions", {
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_tokens": max_tokens, "temperature": temperature,
            "chat_template_kwargs": {"enable_thinking": False}, **sampling})
        self.last_finish = d["choices"][0].get("finish_reason")
        return (d["choices"][0]["message"].get("content") or "").strip()

    def word_search(self, stem, pattern, n=10):
        q = urllib.parse.urlencode({"content": stem, "pattern": pattern, "format": "xml", "pageLength": n})
        try:
            root = ET.fromstring(http_get(f"{self.kiwix}/search?{q}", timeout=30))
        except Exception:
            return []
        out = []
        for it in root.iter("item"):
            link = it.findtext("link") or ""
            path = urllib.parse.unquote(link.split(f"/content/{stem}/", 1)[-1])
            out.append((path, re.sub(r"<[^>]+>", "", it.findtext("title") or path)))
        return out

    def article(self, stem, path):
        return http_get(f"{self.kiwix}/content/{stem}/{urllib.parse.quote(path)}", timeout=60)

    # ---------- layer 1: areas + search terms ----------
    def plan(self, question):
        areas = "\n".join(f"- {k}: {v['en']} / {v['cs']}" for k, v in self.topics["areas"].items())
        sys_p = ("You route questions in an offline library. Reply with JSON only: "
                 '{"areas": [1-3 area names], "en": "short English search query", '
                 '"cs": "short Czech search query (basic word forms)", '
                 '"keywords": ["3-6 key terms in English and Czech, incl. Czech base forms"]}')
        # the schema keeps a small model from repeating keywords until the reply is cut off
        # (no maxLength: string length limits make llama-server's sampling twice as slow)
        schema = {"type": "object", "required": ["areas", "en", "cs", "keywords"], "properties": {
            "areas": {"type": "array", "minItems": 1, "maxItems": 3,
                      "items": {"type": "string", "enum": list(self.topics["areas"])}},
            "en": {"type": "string"}, "cs": {"type": "string"},
            "keywords": {"type": "array", "maxItems": 6, "items": {"type": "string"}}}}
        known = self.known_terms(question)
        terms = [k["en"] for k in known]
        hint = ("\nCorrect translations: " + "; ".join(terms)) if terms else ""
        try:
            raw = self.chat(sys_p, f"Areas:\n{areas}\n\nQuestion: {question}{hint}", max_tokens=300, temperature=0,
                            response_format={"type": "json_schema", "json_schema": {"name": "plan", "schema": schema}})
        except Exception:      # no AI (model missing, too little memory): search everything as typed
            raw = ""
            self.ai = False
        m = re.search(r"\{.*\}", raw, re.S)
        try:
            p = json.loads(m.group(0)) if m else {}
        except ValueError:
            p = {}
        p["areas"] = [a for a in p.get("areas", []) if a in self.topics["areas"]][:3]
        p.setdefault("en", question); p.setdefault("cs", question); p.setdefault("keywords", [])
        p["lang"] = "cs" if is_czech(question) else "en"
        if terms:                  # never trust the model over the list
            p["en"] = re.sub(r" *\(.*?\)", "", " ".join(terms))
            p["keywords"] = []
        if p["lang"] == "cs":
            p["cs"] = question
        p["cs_terms"] = [k["cs"] for k in known if k.get("cs")]      # what Czech articles call it
        return p

    def known_terms(self, question):
        words, out, used = [fold(w) for w in content_words(question)], [], set()
        for key, en in sorted(self.cs_terms.items(), key=lambda x: -len(x[0])):
            ks = key.split()
            if all(any(w == k[:-1] if k.endswith("=") else w.startswith(k) for w in words) for k in ks) and not used & set(ks):
                out.append({"en": en} if isinstance(en, str) else en); used |= set(ks)
        return out

    def title_search(self, stem_, text):
        """Articles whose title matches the words of text, whatever their Czech ending."""
        words = content_words(text)[:6]
        stems = [stem(fold(w)) for w in words]
        found = {}
        # accented stems: Kiwix completes the last word, so "popálen" finds "Popálenina"
        for w, s_ in zip(words, stems):
            for path, title in self.suggest(stem_, w[:len(s_)], 50) + self.suggest(stem_, w, 10):
                sc = title_score(title, stems)
                if sc >= 0.5 and not JUNK.match(title):
                    found[path] = (sc, title)
        return [(p, t, sc) for p, (sc, t) in sorted(found.items(), key=lambda x: (-x[1][0], len(x[1][1])))[:10]]

    def suggest(self, stem_, term, n):
        q = urllib.parse.urlencode({"content": stem_, "term": term, "count": n})
        try:
            rows = json.loads(http_get(f"{self.kiwix}/suggest?{q}", timeout=30))
        except Exception:
            return []
        return [(x["path"], re.sub(r"<[^>]+>", "", x.get("value", ""))) for x in rows
                if x.get("kind") != "pattern" and x.get("path")]

    def books_for(self, areas):
        ids = [i for a in areas for i in self.topics["areas"][a]["items"]] + self.topics.get("fallback_items", [])
        ids = [i for i in dict.fromkeys(ids) if i in self.books]
        return ids or list(self.books)

    # ---------- layer 2: articles ----------
    def find_articles(self, question, plan, setup="C", k=5):
        """setup A: word search only; B: + light index; C: + full index (critical collections)."""
        ranked = {}            # (item, path) -> {score, title, via}

        czech = plan.get("lang") == "cs"

        def book_lang(iid):
            m = re.search(r"_(cs|en|de)(_|$)", self.books[iid]["stem"])
            return m.group(1) if m else "mul"

        def add(lst, iid, via, w=1.0):
            # a Czech question: Czech books count double, English ones rest on a translation
            w *= 2.0 if czech and book_lang(iid) == "cs" else 1.0
            for r, (path, title) in enumerate(lst):
                if JUNK.match(title) or JUNK.match(path):
                    continue
                key = (iid, path)
                e = ranked.setdefault(key, {"score": 0.0, "title": title, "via": set()})
                e["score"] += w / (K_RRF + r); e["via"].add(via)

        ids = self.books_for(plan["areas"])
        if czech:
            ids += [i for i in self.books if book_lang(i) == "cs" and i not in ids]
        cs_words = " ".join(content_words(question))
        for iid in ids:
            stem_, bl = self.books[iid]["stem"], book_lang(iid)
            if czech and bl == "cs":
                queries, titles = [question, cs_words], cs_words
            else:
                queries = [question, plan["en"], plan["cs"], " ".join(plan["keywords"][:4])]
                titles = plan["en"] if czech else question
            for q in dict.fromkeys(queries):
                if q.strip():
                    add(self.word_search(stem_, q, 10), iid, "words")
            for tq in dict.fromkeys([titles] + (plan.get("cs_terms", []) if bl == "cs" else [])):
                hits = self.title_search(stem_, tq)
                add([(p, t) for p, t, sc in hits], iid, "title", 2.0 if hits and hits[0][2] > 0.95 else 1.0)
        if setup in ("B", "C") and self.emb_ok():
            qv = self.embed(list(dict.fromkeys([question, plan["en"], plan["cs"]])), "query")
            for iid in ids:
                for mode, idx in self.books[iid]["index"].items():
                    if mode == "full" and setup != "C":
                        continue
                    hits = {}
                    for v in qv:
                        for sc, i in idx.search(v, 20):
                            p, t, s = idx.doc(i)
                            if p not in hits or hits[p][0] < sc:
                                hits[p] = (sc, t)
                    add([(p, t) for p, (sc, t) in sorted(hits.items(), key=lambda x: -x[1][0])],
                        iid, mode)
        best, titles = [], set()     # the same article is often in two books: keep the best one
        for key, e in sorted(ranked.items(), key=lambda x: -x[1]["score"]):
            if fold(e["title"]) not in titles:
                titles.add(fold(e["title"])); best.append((key, e))
            if len(best) == k:
                break
        return [{"item": iid, "stem": self.books[iid]["stem"], "path": p, "title": e["title"],
                 "via": sorted(e["via"])} for (iid, p), e in best]

    # ---------- layer 3: sections ----------
    def is_medical(self, question, plan, secs=()):
        """Health question? Errs towards yes: a quoted article is never worse than an invented answer."""
        med = set(self.topics["areas"].get("medicine", {}).get("items", []))
        n = sum(s["item"] in med for s in secs[:3])
        return bool(MEDICAL.search(fold(question))) or n >= 2 or ("medicine" in plan["areas"] and n >= 1)

    MAX_EMBED = 40     # about 10-15 s on a 4-core PC; long articles have hundreds of passages

    def preselect(self, secs, question, plan):
        """Cheap first cut before the slow embedding: keep passages whose heading fits the kind of question,
        article openings, and those sharing most words with the question."""
        if len(secs) <= self.MAX_EMBED:
            return secs
        q = fold(question); want = next((h for pat, h in INTENT if pat.search(q)), None)
        stems = {stem(fold(w)) for w in content_words(f"{question} {plan['en']} {' '.join(plan.get('cs_terms', []))}")}
        order = {}
        for i, s in enumerate(secs):
            h, body, art = fold(s["section"]), set(re.findall(r"\w+", fold(s["text"]))), (s["stem"], s["path"])
            rank = order.setdefault(art, len(order))            # 0 = best article
            sc = 3.0 * bool(want and want.search(h)) + 1.5 * (not s["section"]) - 2.0 * bool(OFFTOPIC.search(h)) - 0.5 * rank
            sc += 2.0 * sum(any(w.startswith(x) for w in body | set(h.split())) for x in stems) / max(len(stems), 1)
            s["pre"] = sc
        keep = sorted(range(len(secs)), key=lambda i: -secs[i]["pre"])[:self.MAX_EMBED]
        return [secs[i] for i in sorted(keep)]

    def best_sections(self, question, plan, arts, n=3):
        secs = []
        for a in arts:
            try:
                for h, t in sections_text(self.article(a["stem"], a["path"])):
                    if SOURCES.search(fold(h)):
                        continue
                    for c in range(0, max(len(t.split()), 1), 120):
                        chunk = " ".join(t.split()[c:c + 150])
                        if len(chunk) > 80 and not MARKUP.search(chunk):
                            secs.append({**a, "section": h, "text": chunk, "quote": whole_sentences(t, c, 150),
                                         "opening": whole_sentences(t, 0, 220)})
            except Exception:
                continue
        if not secs:
            return []
        secs = self.preselect(secs, question, plan)
        if not self.emb_ok():
            return [{**s, "score": 1.0} for s in secs[:n]]
        qv = self.embed([question, plan["en"]], "query")
        sv = self.embed([f"{s['title']} — {s['section']}: {s['text']}" for s in secs], "passage")
        sc = (sv @ qv.T).max(axis=1)
        rank = sc.copy()
        if self.is_medical(question, plan, arts):
            # prefer the part of the article that answers this kind of question
            q = fold(question)
            want = next((h for pat, h in INTENT if pat.search(q)), None)
            dose = bool(INTENT[0][0].search(q))
            # names in the question ("paracetamol"), as stems; everyday question words don't count
            names = {stem(fold(w)) for w in content_words(f"{question} {plan['en']} {' '.join(plan.get('cs_terms', []))}")
                     if len(w) > 4} - {stem(w) for w in GENERIC}
            for i, s in enumerate(secs):
                h = fold(f"{s['section']}")
                about = any(w.startswith(x) for x in names for w in re.findall(r"\w+", fold(s["title"])))
                if dose and not about:
                    rank[i] -= 0.2            # never show another medicine's dose first
                if want and want.search(h) and (about or not names):
                    rank[i] += 0.04
                    s["quote"] = s["opening"]     # instructions and symptom lists start at the beginning
                elif OFFTOPIC.search(h):
                    rank[i] -= 0.04
        out, seen = [], set()        # one passage per section, so three passages are three different parts
        for i in np.argsort(-rank):
            key = (secs[i]["stem"], secs[i]["path"], secs[i]["section"])
            if key not in seen:
                seen.add(key); out.append({**secs[i], "score": round(float(sc[i]), 3)})
            if len(out) == n:
                break
        return out

    # ---------- answer ----------
    NOT_FOUND = 0.80   # e5 cosine: below this the best section is unlikely to answer (tuned in T2.5)

    def ask(self, question, setup="C"):
        self.ai = True
        t = {"start": time.time()}
        plan = self.plan(question); t["plan"] = time.time()
        arts = self.find_articles(question, plan, setup); t["articles"] = time.time()
        secs = self.best_sections(question, plan, arts); t["sections"] = time.time()
        czech = is_czech(question)
        res = {"question": question, "plan": plan, "articles": arts, "sections": secs,
               "notices": [b["notice"] for b in self.books.values() if b["notice"]]}
        res["mode"] = "ai"
        if not secs or max(s["score"] for s in secs) < self.NOT_FOUND:
            res["found"] = False
            res["answer"] = ("V knihovně jsem nenašel nic, co by na to odpovídalo. Níže jsou nejbližší výsledky hledání."
                             if czech else "I couldn't find anything in the library that answers this. "
                             "The closest search results are below.")
        elif self.is_medical(question, plan, secs):
            # small models get medical facts wrong (tests/m2), so show the articles' own words
            res["found"], res["mode"] = True, "quote"
            res["answer"] = (
                "Zdravotní otázka: místo odpovědi asistenta vidíte přesný text z článků. Zkontrolujte, že článek je opravdu "
                "o vašem problému. Při ohrožení života volejte 155 nebo 112." if czech else
                "Health question: instead of an answer by the assistant, this is the exact text of the articles. Check that the "
                "article really is about your problem. In a life-threatening emergency call 112.") + "".join(
                f"\n\n[{i+1}] {s['title']}{' — ' + s['section'] if s['section'] else ''}\n{s['quote']}"
                for i, s in enumerate(secs))
        else:
            src = "\n\n".join(f"[{i+1}] {s['title']} — {s['section'] or 'intro'}:\n{s['text']}"
                              for i, s in enumerate(secs))
            lang = "Czech" if czech else "English"
            sys_p = (f"You answer from the numbered sources only, in {lang}. Be short and practical "
                     "(3-6 sentences). Put the source number in brackets after each fact, e.g. [1]. "
                     "If the sources don't contain the answer, say so plainly. Never invent facts.")
            res["found"] = True
            try:
                raw = self.chat(sys_p, f"Sources:\n{src}\n\nQuestion: {question}", max_tokens=250,
                                repeat_penalty=1.15, repeat_last_n=256, presence_penalty=0.3)
                res["answer"] = clean_answer(raw, len(secs), truncated=self.last_finish == "length")
            except Exception:
                self.ai = False
                res["answer"] = ("Asistent není k dispozici; zde jsou nejvhodnější části článků:" if czech else
                                 "The assistant is off; here are the best matching parts of the articles:") + \
                    "".join(f"\n\n[{i+1}] {s['title']} — {s['section'] or 'intro'}: {s['text'][:600]}…"
                            for i, s in enumerate(secs))
        res["ai"] = self.ai
        t["answer"] = time.time()
        res["timing"] = {k: round(t[k] - t["start"], 1) for k in ("plan", "articles", "sections", "answer")}
        res["links"] = [f"/content/{s['stem']}/{urllib.parse.quote(s['path'])}" for s in secs]
        return res
