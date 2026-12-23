"""Questions an offline drive can't answer (live data, private people) vs ordinary ones. Run: python3 test_offline_questions.py"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "app"))
from librarian import LIVE, PERSONAL, NO_ANSWER, fold

OFFLINE = ["Who won yesterday's football match?", "Jaký je dnešní kurz eura?", "What is the current price of bitcoin?",
           "Jaké bude zítra počasí v Brně?", "What is my neighbour's phone number?", "What is today's date?",
           "Jaké je telefonní číslo na souseda?", "What is the exchange rate of the dollar?"]
ORDINARY = ["Jak dlouho dnes vařit vodu?", "How do I treat a burn today?", "Kde bydlí jezevec?", "Who won World War II?",
            "Jak předpovědět počasí podle mraků?", "Kurz první pomoci", "How to forecast weather from clouds?",
            "Jaká je aktuální doporučená dávka paracetamolu?", "Jaké je jednotné evropské číslo tísňového volání?",
            "My friend's leg is broken, what do I do?", "Můj soused má horečku, co dělat?",
            "My doctor's advice was to rest, is that right?"]
SAYS_NO = ["The sources don't contain information about this.", "Zdroje neobsahují odpověď na tuto otázku."]
ANSWERS = ["Boil water for at least one minute [1].", "Přiložte studený obklad [2]."]

off = lambda q: bool(LIVE.search(fold(q)) or PERSONAL.search(fold(q)))
bad = [q for q in OFFLINE if not off(q)] + [q for q in ORDINARY if off(q)] + \
      [a for a in SAYS_NO if not NO_ANSWER.search(fold(a))] + [a for a in ANSWERS if NO_ANSWER.search(fold(a))]
for b in bad:
    print("wrong:", b)
n = len(OFFLINE) + len(ORDINARY) + len(SAYS_NO) + len(ANSWERS)
print(f"{n - len(bad)}/{n} passed"); sys.exit(1 if bad else 0)
