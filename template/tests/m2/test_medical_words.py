#!/usr/bin/env python3
"""Word list and health-question detection, no services needed. Run with vendor/pyenv/bin/python."""
import json, os, sys
R = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(R, "app"))
from librarian import Librarian, MEDICAL, fold, is_czech, whole_sentences  # noqa: E402
L = Librarian.__new__(Librarian)
L.cs_terms = json.load(open(os.path.join(R, "config", "cs-terms.json")))["terms"]
TERMS = [("Jak se léčí angína?", "tonsillitis"), ("Co je angina pectoris?", "angina pectoris"), ("Jak ošetřit spáleninu?", ""),
         ("Jaké jsou duševní nemoci?", ""), ("K čemu je dusík?", ""), ("Manžel se dusí", "choking"),
         ("Jak léčit kvasinkovou infekci?", ""), ("Jak upéct chléb z kvasu?", "sourdough"), ("Jak poznat mrtvici?", "stroke"),
         ("Jaké jsou příznaky zánětu slepého střeva?", "appendicitis"), ("Jak poznat otravu houbami?", "mushroom poisoning")]
HEALTH = [("Teče mi krev z rány", 1), ("jak poznam infekci mocovych cest", 1), ("How do I treat a snake bite?", 1),
          ("Kolik ibuprofenu můžu vzít za den?", 0), ("How do you tie a bowline knot?", 0), ("Jak funguje fotovoltaický článek?", 0),
          ("Which frequencies does PMR446 use?", 0)]     # 0 = words alone don't tell; the plan or the source book still can
bad = 0
for q, want in TERMS:
    got = "; ".join(k["en"] for k in L.known_terms(q)); ok = (want in got) if want else not got
    bad += not ok; print("ok  " if ok else "FAIL", q, "->", got or "-")
for q, want in HEALTH:
    ok = bool(MEDICAL.search(fold(q))) == bool(want); bad += not ok; print("ok  " if ok else "FAIL", q, "health words:", want)
for q, want in [("jak poznam infekci", 1), ("How do I stop bleeding?", 0), ("Was ist das?", 0)]:
    ok = is_czech(q) == bool(want); bad += not ok; print("ok  " if ok else "FAIL", q, "czech:", want)
t = whole_sentences("One two three. Four five six. Seven eight nine. Ten eleven twelve.", 4, 3)
ok = t == "… Four five six. Seven eight nine. …"; bad += not ok; print("ok  " if ok else "FAIL", t)
sys.exit(bad > 0)
