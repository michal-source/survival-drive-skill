#!/usr/bin/env python3
"""Unit tests for librarian.clean_answer (no services needed). Cases are real bad outputs of the 0.8B model."""
import os, sys, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "app"))
try:
    import numpy  # noqa: F401
except ImportError:
    sys.modules["numpy"] = types.SimpleNamespace(array=lambda *a, **k: None, uint8=None)
from librarian import clean_answer

LOOP = ("[1] UV water filters are the most effective method for disinfecting bacteria [2] Decreasing turbidity involves "
        "adding salt and lime to water [3] Water purification by the ecosystem offers benefits [4] Artificial ecosystems "
        "work similarly [9] The Business Insider recipe suggests adding sun, salt, and lime juice to water "
        + " ".join(f"[{i}] The Business Insider recipe suggests adding lime juice to water" for i in range(12, 22)) + " [22] The")
DUP = ("Boiling water is the most cost-effective method [1]. Bottling safe water is a viable business [2]. "
       "If you have access to safe water, you can start by bottling it [8]. If you have access to safe water, you can "
       "start by bottling it [13]. Fecal matter causes diarrhea [5][1, 2].")
cases = [
    (clean_answer(LOOP, 3, truncated=True),
     "[1] UV water filters are the most effective method for disinfecting bacteria [2] Decreasing turbidity involves "
     "adding salt and lime to water [3] Water purification by the ecosystem offers benefits"),
    (clean_answer(DUP, 3), "Boiling water is the most cost-effective method [1]. Bottling safe water is a viable business [2]. "
     "Fecal matter causes diarrhea [1][2]."),
    (clean_answer("Převařte vodu alespoň 1 minutu [1]. Ve vyšších polohách 3 minuty [2]. Chlorové tablety [4]", 2, truncated=True),
     "Převařte vodu alespoň 1 minutu [1]. Ve vyšších polohách 3 minuty [2]."),
    (clean_answer("Zdroje neobsahují odpověď na tuto otázku.", 3), "Zdroje neobsahují odpověď na tuto otázku."),
    (clean_answer("Boil water for one minute [1] and let it cool before drinking [2]. Store it covered [1].", 3),
     "Boil water for one minute [1] and let it cool before drinking [2]. Store it covered [1]."),
]
bad = [(i, got, want) for i, (got, want) in enumerate(cases, 1) if got != want]
for i, got, want in bad:
    print(f"case {i} FAILED\n  got:  {got}\n  want: {want}")
print(f"{len(cases) - len(bad)}/{len(cases)} passed"); sys.exit(1 if bad else 0)
