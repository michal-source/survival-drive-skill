"""Shared text extraction for ZIM HTML (index builder + librarian app). Stdlib only."""
import re
from html.parser import HTMLParser

SKIP_SECTIONS = re.compile(r"^(references|external links|see also|notes|further reading|sources|bibliography|"
                           r"reference|literatura|reference|externí odkazy|související články|poznámky|odkazy|"
                           r"einzelnachweise|weblinks|literatur|siehe auch|anmerkungen)$", re.I)


class Text(HTMLParser):
    """HTML -> list of (section heading, [paragraph texts]). Drops scripts, styles, tables,
    navigation boxes, reference markers and maths markup."""
    SKIP = {"script", "style", "table", "sup", "math", "nav", "figure", "noscript", "header", "footer"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.sections = [["", []]]
        self.depth_skip = 0
        self.buf, self.in_h = [], None

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.depth_skip += 1
        elif tag in ("h2", "h3") and not self.depth_skip:
            self.flush(); self.in_h = []
        elif tag in ("p", "li", "dd", "div", "br") and not self.depth_skip:
            self.flush()

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.depth_skip = max(0, self.depth_skip - 1)
        elif tag in ("h2", "h3") and self.in_h is not None:
            self.sections.append([" ".join("".join(self.in_h).split()), []]); self.in_h = None
        elif tag in ("p", "li", "dd"):
            self.flush()

    def handle_data(self, d):
        if self.depth_skip:
            return
        if self.in_h is not None:
            self.in_h.append(d)
        else:
            self.buf.append(d)

    def flush(self):
        t = " ".join("".join(self.buf).split())
        self.buf = []
        if len(t) > 30:
            self.sections[-1][1].append(t)


def parse(raw):
    p = Text()
    try:
        p.feed(raw.decode("utf-8", "replace")); p.flush()
    except Exception:
        return []
    return [(h, ps) for h, ps in p.sections if ps and not SKIP_SECTIONS.match(h or "x")]


def words(s, n):
    w = s.split()
    return " ".join(w[:n])



def sections_text(raw_bytes):
    """[(heading, text)] with paragraphs joined; empty heading = lead section."""
    return [(h, " ".join(ps)) for h, ps in parse(raw_bytes)]
