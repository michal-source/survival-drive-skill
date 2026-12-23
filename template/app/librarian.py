"""Librarian core (spec §5.1–5.2): pick areas, find articles, find sections, answer with citations.

Talks only to local services on 127.0.0.1: kiwix-serve (content + word search), llama-server
(tier 0 model) and a second llama-server in embedding mode (multilingual-e5-small).
Needs numpy (vendored with portable Python on the drive).
"""
import json, os, re, sqlite3, threading, time, unicodedata, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
import xml.etree.ElementTree as ET
import numpy as np
from zimtext import sections_text

K_RRF = 60
SEARCH_THREADS = int(os.environ.get("SD_SEARCH_THREADS", "1"))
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


# not "was", "man", "die": English words too
GERMAN = set("der das und ist wie ich nicht mit für eine einen kann welche wann warum bei sich auf wird mein meine muss soll lange tun gegen hilft".split())


# questions about a word itself: meaning, translation, spelling (folded, without accents)
WORD_QUESTION = re.compile(r"\b(mean(s|ing)?|definition|define|translat\w*|synonym\w*|spell\w*|etymolog\w*|"
                           r"how do you say|in (english|czech|german)|znamena|vyznam\w*|preklad\w*|preloz\w*|"
                           r"synonym\w*|pravopis\w*|anglicky|cesky|nemecky|slovo|slova)\b")


# questions an offline library can't answer: live data (news, prices, weather, results) and personal
# data about people; folded text, no accents
LIVE = re.compile(
    r"\b(yesterday'?s?|today'?s (news|date|price|rate|weather|match|game|results?|headlines)|tonight'?s (match|game|weather)|"
    r"tomorrow'?s weather|weather (tomorrow|today|this week)|right now in|current (price|rate|score|weather|news|exchange)|"
    r"latest (news|results?|score)|price of (bitcoin|gold|oil|shares?)|exchange rate|stock price|weather forecast for|"
    r"vcera|vcerejs\w*|dnesni (kurz|pocasi|zpravy|datum|cena|zapas|vysledky)|zitrejsi pocasi|"
    r"(zitra|dnes|zitrejsi|dnesni|bude) pocasi|pocasi (zitra|dnes|na vikend)|predpoved pocasi na|"
    r"aktualni (cena|kurz|pocasi|zpravy|vysledky)|kurz (eura|dolaru|meny|koruny|bitcoinu)|"
    r"cena (bitcoinu|zlata|akcii|benzinu|nafty))\b")
PERSONAL = re.compile(
    r"\b(my (neighbou?r|friend|boss|doctor|colleague)'?s? (phone|number|address|e-?mail)|phone number of (my|a person)|(home )?address of my|"
    r"telefonni cislo (na|souseda|kamarada)|cislo na (souseda|kamarada|sousedku)|adresa (souseda|kamarada)|"
    r"(telefon|cislo|adresa|e-?mail)\w* (meho|me|na meho|na moji) (souseda|sousedky|kamarada|kamaradky))\b")
# the assistant saying its sources don't answer
NO_ANSWER = re.compile(r"(sources? (do(es)?n'?t|do(es)? not) (contain|mention|say|include|cover|answer)|"
                       r"no (relevant )?information (about|on)|cannot be answered from|not (mentioned|covered) in the sources|"
                       r"zdroje? (neobsahuj|neuvad|nezmi\w*|neodpov)|v (uvedenych )?zdrojich (neni|nejsou|chybi))")


def is_german(q):
    """German question: umlauts/ß or at least two common German words."""
    w = set(re.findall(r"\w+", q.lower()))
    return bool(re.search(r"[äöüß]", q.lower())) or len(w & GERMAN) >= 2


def is_czech(q):
    """Czech, also when typed without accents."""
    return bool(CZ.search(q.lower())) or bool(set(re.findall(r"[a-z]+", q.lower())) & {
        "jak", "co", "kdy", "jake", "jaky", "jaka", "proc", "kolik", "kde", "delat", "pri", "mam", "muzu", "poznam"})


# ---------- health questions: quote, don't write ----------
MEDICAL = re.compile(r"\b(krvac|krev|rana\b|rany\b|ranu|zlomen|otrav|horeck|bolest|boli\b|infek|zanet|zachvat|bezvedom|"
                     r"davk|lek[uy]?\b|prask|porod|tehot|popal|omrz|upal|duse?n|dusi|kous[nl]|stipn|ustkn|priznak|nemoc|prvni pomoc|"
                     r"bleed|wound|fracture|poison|fever|pain\b|infect|seizure|dose|dosage|medicine|pregnan|burn|bite|sting|"
                     r"chok|symptom|disease|first aid|unconscious|"
                     # doses and medicines: always quoted, never paraphrased ("kolik ibuprofenu muzu vzit")
                     r"tablet|pilul|prasek na|sirup|mast\b|antibiot|ibuprofen|paracetamol|aspirin|acylpyrin|"
                     r"brufen|nurofen|panadol|ibalgin|paralen|diclofenac|insulin|inzulin|medication|drug\b)")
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
        if self.full_in_ram:      # kept as int8 (a quarter of float32), widened piece by piece in search()
            self.i8 = np.array(self.i8)

    def doc(self, i):
        f = self._docs[i].decode("utf-8", "replace").split("\t")
        return f[0], " ".join(f[1:-1]), f[-1]       # a title may contain a tab (older indexes)

    def search(self, qv, k=20):
        if self.full_in_ram:
            sc = np.empty(len(self.i8), dtype=np.float32)
            for s in range(0, len(sc), 65536):
                sc[s:s + 65536] = (self.i8[s:s + 65536].astype(np.float32) @ qv) / 127.0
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


class PdfIndex(Index):
    """Passages of the PDFs inside one ZIM (bin/build-pdf-index.py): vectors plus texts.db, which also
    does the word search, because Kiwix's own search doesn't look into PDFs."""

    def __init__(self, folder):
        self.meta = json.load(open(os.path.join(folder, "meta.json")))
        self.vectors = self.meta.get("vectors", True)
        if self.vectors:
            super().__init__(folder)
        # immutable: the drive may be read-only, and SQLite must not leave files next to the database
        uri = "file:" + urllib.parse.quote(os.path.abspath(os.path.join(folder, "texts.db"))) + "?mode=ro&immutable=1"
        self.db, self.lock = sqlite3.connect(uri, uri=True, check_same_thread=False), threading.Lock()

    def sql(self, q, args):
        with self.lock:
            return self.db.execute(q, args).fetchall()

    def passage(self, i):
        """(path, book title, page, text)"""
        return self.sql("select path, title, page, text from p where id=?", (i,))[0]

    def words(self, text, k=20):
        """Passage ids by word search: those with all words first, then those with most of them."""
        ws = list(dict.fromkeys(fold(w) for w in content_words(text)))[:8]
        out = []
        for op in (" AND ", " OR ") if len(ws) > 1 else (" AND ",):
            if ws and len(out) < k:
                out += [r[0] for r in self.sql("select rowid from fts where fts match ? order by bm25(fts, 2.0, 1.0) limit ?",
                                               (op.join(f'"{w}"' for w in ws), k)) if r[0] not in out]
        return out[:k]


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
            b = {"stem": stem, "title": v.get("name") or stem, "index": {}, "notice": None, "category": v.get("category")}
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
            meta = os.path.join(self.data, "index", f"{stem}.pdf", "meta.json")
            if os.path.exists(meta) and json.load(open(meta))["count"] and not os.environ.get("SD_NO_PDF"):
                b["pdf"] = PdfIndex(os.path.dirname(meta))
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
        if MEDICAL.search(fold(question)) and "medicine" in self.topics["areas"]:
            # a health question is searched in the medical books first, whatever the model picked;
            # stories and travel guides mention dog bites too, but don't answer them
            p["areas"] = ["medicine"] + [a for a in p["areas"] if a not in ("medicine", "books_children")][:2]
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

    def title_search(self, stem_, text, subject=None):
        """Articles whose title matches the words of text, whatever their Czech ending.
        subject: the question's main topic from the plan ("bowline knot"); a title made only of its
        words ("Bowline", "Potato") is the article about it, though it covers few of the question's words."""
        words = content_words(text)[:6]
        stems = [stem(fold(w)) for w in words]
        subj = [stem(fold(w)) for w in content_words(subject or "")]
        found = {}
        # accented stems: Kiwix completes the last word, so "popálen" finds "Popálenina"
        for w, s_ in zip(words, stems):
            # the stem prefix (50 results) already holds what the whole word (10) would find when they're
            # the same text, as for most English words; each lookup costs ~3 s on the big Wikipedia
            terms = [(w[:len(s_)], 50)] + ([(w, 10)] if w[:len(s_)] != w else [])
            for path, title in [x for t_, n_ in terms for x in self.suggest(stem_, t_, n_)]:
                sc = title_score(title, stems)
                if subj and title_score(title, subj) > 0 and sc > 0 and all(
                        any(w.startswith(s) and len(w) - len(s) <= 4 for s in subj)
                        for w in re.findall(r"\w+", fold(title)) if len(w) > 2 and w not in STOP):
                    sc = max(sc, 0.96)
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
        if not is_german(question):     # German collections answer German questions only (and are big: slow)
            ids = [i for i in ids if book_lang(i) != "de"]
        if not WORD_QUESTION.search(fold(question)):
            # dictionaries answer "what does X mean / how do you say X", not how-to questions; Wiktionary
            # costs 10-20 s per question and its entries crowded out real sources ("fire striker — Noun")
            ids = [i for i in ids if self.books[i]["category"] != "dictionary"]
        if czech:
            # every Czech collection, except novels and dictionaries unless the question is about books
            ids += [i for i in self.books if book_lang(i) == "cs" and i not in ids and
                    (self.books[i]["category"] not in ("books", "dictionary") or "books_children" in plan["areas"])]
        cs_words = " ".join(content_words(question))
        subject = (plan.get("keywords") or [""])[0]

        def searches(iid):
            """Kiwix word and title searches for one collection: [(results, via, weight)]."""
            stem_, bl, out = self.books[iid]["stem"], book_lang(iid), []
            if czech and bl == "cs":
                queries, titles = [question, cs_words], cs_words
            else:
                queries = [question, plan["en"], plan["cs"], " ".join(plan["keywords"][:4])]
                titles = plan["en"] if czech else question
            for q in dict.fromkeys(queries):
                if q.strip():
                    out.append((self.word_search(stem_, q, 10), "words", 1.0))
            for tq in dict.fromkeys([titles] + (plan.get("cs_terms", []) if bl == "cs" else [])):
                hits = self.title_search(stem_, tq, subject)
                out.append(([(p, t) for p, t, sc in hits], "title", 2.0 if hits and hits[0][2] > 0.95 else 1.0))
            return out

        # one at a time by default: on a spinning USB disk parallel searches make the head jump
        # between files and are several times slower; SD_SEARCH_THREADS=4 helps on an SSD.
        # Results are added in the same order either way, so the ranking doesn't change
        with ThreadPoolExecutor(SEARCH_THREADS) as ex:
            for iid, res in zip(ids, ex.map(searches, ids)):
                for lst, via, w in res:
                    add(lst, iid, via, w)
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
        # PDFs: the book is the "article"; remember which of its passages matched
        for iid in ids:
            idx = self.books[iid].get("pdf")
            if not idx or setup == "A":
                continue
            lists = [idx.words(q) for q in dict.fromkeys([plan["en"] if czech else question, plan["en"]])]
            if idx.vectors and self.emb_ok():
                lists += [[i for _, i in idx.search(v, 20)] for v in qv]
            pas = {}
            for lst in lists:
                for r, i in enumerate(lst):
                    pas[i] = pas.get(i, 0) + 1 / (K_RRF + r)
            order, seen = sorted(pas, key=lambda i: -pas[i]), []
            for i in order:
                path, title, _, _ = idx.passage(i)
                if path not in [p for p, _ in seen]:
                    seen.append((path, title))
                ranked.setdefault((iid, path), {"score": 0.0, "title": title, "via": set()}).setdefault("hits", []).append(i)
            add(seen[:5], iid, "pdf", 2.0)
        best, titles = [], set()     # the same article is often in two books: keep the best one
        for key, e in sorted(ranked.items(), key=lambda x: -x[1]["score"]):
            if fold(e["title"]) not in titles:
                titles.add(fold(e["title"])); best.append((key, e))
            if len(best) == k:
                break
        if not any("hits" in e for _, e in best):
            # PDF books rank below articles found several ways; give the best one a place,
            # so its passage competes on its own merit in best_sections()
            pdf = next(((key, e) for key, e in sorted(ranked.items(), key=lambda x: -x[1]["score"])
                        if "hits" in e and fold(e["title"]) not in titles), None)
            if pdf:
                best.append(pdf)
        return [{"item": iid, "stem": self.books[iid]["stem"], "path": p, "title": e["title"],
                 "via": sorted(e["via"]), **({"hits": e["hits"][:12]} if "hits" in e else {})} for (iid, p), e in best]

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
        czech = plan.get("lang") == "cs"
        for a in arts:
            if a.get("hits"):        # a PDF book: the passages found, each on its page
                for i in a["hits"]:
                    _, _, page, text = self.books[a["item"]]["pdf"].passage(i)
                    secs.append({**{k: v for k, v in a.items() if k != "hits"}, "section": f"{'strana' if czech else 'page'} {page}",
                                 "page": page, "text": text, "quote": text, "opening": text})
                continue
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
                if s.get("page"):
                    rank[i] -= 0.01           # books on the drive are often decades old: prefer the medical wikis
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
        fq = fold(question)
        if LIVE.search(fq) or PERSONAL.search(fq):
            # offline: no news, prices, weather or results, and no data about private people
            res["found"], res["mode"] = False, "offline"
            res["answer"] = (
                "Na tohle disk odpovědět neumí: funguje bez internetu, takže nezná dnešní zprávy, ceny, kurzy, počasí ani "
                "výsledky a nemá údaje o soukromých lidech. Níže jsou články, které s otázkou souvisejí."
                if czech else
                "The drive can't answer this: it works without the internet, so it doesn't know today's news, prices, "
                "rates, weather or results, and it has no information about private people. "
                "Related articles are below.")
        elif not secs or max(s["score"] for s in secs) < self.NOT_FOUND:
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
            if any(s.get("page") for s in secs):
                res["answer"] += ("\n\nU knih (se stranou) zkontrolujte rok vydání: starší rady už nemusí platit." if czech else
                                  "\n\nFor books (with a page number), check the year of the edition: older advice may be out of date.")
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
                if NO_ANSWER.search(fold(res["answer"])):
                    # the assistant read the sources and found no answer: say so, keep its words
                    res["found"] = False
                    res["answer"] = ("V knihovně jsem odpověď nenašel. Asistent k nejbližším článkům napsal: "
                                     if czech else "I couldn't find the answer in the library. About the closest "
                                     "articles, the assistant wrote: ") + res["answer"]
                elif not res["answer"].strip():
                    # nothing usable survived the checks: show the passages themselves
                    res["mode"] = "quote"
                    res["answer"] = ("Asistent z nalezených článků nesestavil spolehlivou odpověď; tady jsou "
                                     "nejvhodnější části:" if czech else "The assistant couldn't write a reliable "
                                     "answer from the articles found; here are the best matching parts:") + "".join(
                        f"\n\n[{i+1}] {s['title']} — {s['section'] or 'intro'}: {s['text'][:600]}…"
                        for i, s in enumerate(secs))
            except Exception:
                self.ai = False
                res["answer"] = ("Asistent není k dispozici; zde jsou nejvhodnější části článků:" if czech else
                                 "The assistant is off; here are the best matching parts of the articles:") + \
                    "".join(f"\n\n[{i+1}] {s['title']} — {s['section'] or 'intro'}: {s['text'][:600]}…"
                            for i, s in enumerate(secs))
        res["ai"] = self.ai
        t["answer"] = time.time()
        res["timing"] = {k: round(t[k] - t["start"], 1) for k in ("plan", "articles", "sections", "answer")}
        res["links"] = [f"/content/{s['stem']}/{urllib.parse.quote(s['path'])}" + (f"#page={s['page']}" if s.get("page") else "")
                        for s in secs]
        return res
