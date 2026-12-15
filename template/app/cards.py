"""Emergency quick cards: fixed text, found by keywords, no AI and no search. Stdlib only."""
import html, json, os, re, unicodedata, urllib.parse

CZ = re.compile(r"[ěščřžýáíéúůňťď]", re.I)


def fold(t):
    t = unicodedata.normalize("NFD", t.lower()).replace("’", "'")
    return " ".join("".join(c for c in t if not unicodedata.combining(c)).split())


def esc(s):
    return html.escape(s or "", quote=True)


def join(parts):
    """Passages of one line; a list item without end punctuation gets a comma."""
    out = parts[0]
    for p in parts[1:]:
        out += (" " if out.rstrip('"')[-1] in ".?!,;:" else ", ") + p
    return out


class Cards:
    def __init__(self, data):
        here = os.path.dirname(os.path.abspath(__file__))
        self.cards = []
        for f in (os.path.join(data, "quickcards", "cards.json"), os.path.join(here, "..", "config", "quickcards.json")):
            if os.path.isfile(f):
                self.cards = json.load(open(f, encoding="utf-8"))["cards"]
                break

    def match(self, question, limit=2):
        """[(card id, language)] in the order the question mentions them."""
        q, hits = fold(question), []
        for c in self.cards:
            if c.get("not") and re.search(c["not"], q):
                continue
            m = {l: re.search(c[l]["match"], q) for l in ("cs", "en")}
            m = {l: x for l, x in m.items() if x}
            if m:
                lang = "cs" if "cs" in m and ("en" not in m or CZ.search(question)) else "en"
                hits.append((min(x.start() for x in m.values()), c["id"], lang))
        return [(i, l) for _, i, l in sorted(hits)][:limit]

    def get(self, cid, lang):
        return next(c[lang] for c in self.cards if c["id"] == cid)

    def links(self, card, kiwix, stems):
        """Link to the source: the article on this drive when the book is here, else its web address."""
        out = []
        for s in card["sources"]:
            stem = next((x for x in stems if s.get("zim") and x.startswith(s["zim"])), None)
            out.append(f"{kiwix}/content/{stem}/{urllib.parse.quote(s['path'])}" if stem else urllib.parse.quote(s.get("url", ""), safe="%/:?&=#"))
        return out

    def note(self, lang):
        return ("Doslovný text ze zdrojů, ne odpověď asistenta. Slova v [hranatých závorkách] a nadpisy jsou doplněné."
                if lang == "cs" else
                "Exact words of the sources, not an answer by the assistant. Headings and words in [square brackets] are added.")

    def html(self, cid, lang, kiwix, stems=()):
        c = self.get(cid, lang); links = self.links(c, kiwix, stems); h, inlist = [], False
        for ln in c["lines"]:
            if "h" in ln:
                h.append(("</ul>" if inlist else "") + f"<h3>{esc(ln['h'])}</h3>"); inlist = False
                continue
            h.append(("" if inlist else "<ul>") + f"<li>{esc(join(ln['t']))} <small>[{chr(65 + ln['s'])}]</small></li>"); inlist = True
        src = "<br>".join(f"[{chr(65 + i)}] " + (f'<a href="{esc(u)}" target="_blank">{esc(s["name"])}</a>' if u else esc(s["name"]))
                          + f" ({esc(s['licence'])}{', ' + s['copied'] if s.get('copied') else ''})"
                          for i, (s, u) in enumerate(zip(c["sources"], links)))
        return (f'<section class="card" id="{cid}-{lang}" lang="{lang}"><h2>{esc(c["title"])}</h2>{"".join(h)}'
                f'{"</ul>" if inlist else ""}<p class="muted">{self.note(lang)}<br>{src}</p></section>')

    def text(self, cid, lang):
        c = self.get(cid, lang); out = ["=" * 60, c["title"].upper(), "=" * 60]
        for ln in c["lines"]:
            out.append(f"\n{ln['h'].rstrip(':')}:" if "h" in ln else f"- {join(ln['t'])} [{chr(65 + ln['s'])}]")
        out += ["", self.note(lang)] + [f"[{chr(65 + i)}] {s['name']} ({s['licence']}) {s.get('url', '')}".rstrip() for i, s in enumerate(c["sources"])]
        return "\n".join(out) + "\n" + "=" * 60 + "\n"

    def page(self, kiwix, stems=()):
        nav = "".join("<p>" + " · ".join(f'<a href="#{c["id"]}-{l}">{esc(c[l]["title"])}</a>' for c in self.cards) + "</p>"
                      for l in ("cs", "en"))
        return ("<h2>Nouzové karty / Quick cards</h2><p><b>155 / 112</b> (Evropa, Europe) · 999 (UK) · 911 (US)</p>" + nav
                + "".join(self.html(c["id"], l, kiwix, stems) for l in ("cs", "en") for c in self.cards))
