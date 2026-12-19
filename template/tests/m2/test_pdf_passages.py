#!/usr/bin/env python3
"""Passage cutting of bin/build-pdf-index.py: whole sentences, right page, junk left out. Needs numpy + libzim (pyenv)."""
import importlib.util, os, sys
R = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
s = importlib.util.spec_from_file_location("bpi", os.path.join(R, "bin", "build-pdf-index.py"))
m = importlib.util.module_from_spec(s); s.loader.exec_module(m)

body = ("Press firmly on the wound with a clean cloth. Keep pressing for twenty minutes before you look at it. "
        "If the bleeding does not stop, raise the injured part and keep pressing on the wound. ") * 6
pages = [f"FIELD MANUAL\n\n{body}\n\n12", f"FIELD MANUAL\n\n{body}\n\n13",
         "Contents\nChapter 1 .......... 4\nChapter 2 .......... 9\nChapter 3 .......... 17\nIndex .......... 99",
         "Der Verband wird mit der Hand und mit Druck auf die Wunde gelegt, und die Blutung ist zu stillen. " * 4,
         "More infor-\nmation about the bleeding is in this chapter and the next one for the reader. " * 8]
ps = m.passages(pages * 3)
fails = 0
def check(name, ok):
    global fails
    print(("ok   " if ok else "FAIL ") + name); fails += not ok
check("passages found", len(ps) > 5)
check("whole sentences", all(t[0].isupper() and t.rstrip()[-1] in ".!?" for _, t in ps))
check("about 140 words, never over 190", all(20 <= len(t.split()) <= 190 for _, t in ps))
check("running header and page number dropped", not any("FIELD MANUAL" in t or t.endswith(" 12") for _, t in ps))
check("contents page dropped", not any("Chapter" in t for _, t in ps))
check("German kept", any("Verband" in t for _, t in ps))
check("word split at line end joined", any("information" in t for _, t in ps) and not any("infor-" in t for _, t in ps))
check("pages in order, 1-based", [p for p, _ in ps] == sorted(p for p, _ in ps) and ps[0][0] == 1)
check("not English/Czech/German dropped", not m.useful("Le patient doit être placé sur le dos et la plaie doit être lavée avec de l'eau propre " * 3))
sys.exit(1 if fails else 0)
