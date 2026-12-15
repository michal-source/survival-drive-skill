#!/usr/bin/env python3
"""Which questions show which emergency card (no AI, no network)."""
import glob, json, os, sys
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
sys.path.insert(0, os.path.join(R, "app"))
from cards import Cards  # noqa: E402
C = Cards("/nonexistent")
OK = [  # question, expected cards
 ("Soused nedýchá, co mám dělat?", "cpr/cs"), ("jak se dela masaz srdce", "cpr/cs"), ("nereaguje a lape po dechu", "cpr/cs"),
 ("Manžel je v bezvědomí", "cpr/cs"), ("My father collapsed and is not breathing", "cpr/en"), ("How do I do CPR?", "cpr/en"),
 ("he isn't breathing", "cpr/en"), ("he isn’t breathing", "cpr/en"), ("žena nemá puls", "cpr/cs"),
 ("Silně krvácí z nohy, jak to zastavit?", "bleeding/cs"), ("uřízl si prst pilou", "bleeding/cs"), ("jak použít turniket", "bleeding/cs"),
 ("severe bleeding from the leg", "bleeding/en"), ("How to apply a tourniquet", "bleeding/en"), ("pokousal mě pes a silně to krvácí", "bleeding/cs"),
 ("Jak poznám infarkt?", "heart-attack/cs"), ("bolí mě na hrudi", "heart-attack/cs"), ("silná bolest na hrudi", "heart-attack/cs"),
 ("tlak na hrudi a pocení", "heart-attack/cs"), ("signs of a heart attack", "heart-attack/en"), ("I have chest pain", "heart-attack/en"),
 ("Dítě se dusí, co dělat?", "choking/cs"), ("miminko se dusi", "choking/cs"), ("dusí se soustem", "choking/cs"), ("zaskočilo mu jídlo", "choking/cs"),
 ("baby is choking", "choking/en"), ("food stuck in his throat", "choking/en"),
 ("příznaky mrtvice", "stroke/cs"), ("mozkový infarkt", "stroke/cs"), ("babičce poklesl koutek", "stroke/cs"),
 ("How do I recognise a stroke?", "stroke/en"), ("face is drooping on one side", "stroke/en"),
 ("he is choking and stopped breathing", "choking/en cpr/en"),
 # no card
 ("Jak opravit duši kola?", ""), ("dušení masa v páře", ""), ("krvácení z nosu", ""), ("nosebleed won't stop", ""), ("how to bleed brakes", ""),
 ("two-stroke engine won't start", ""), ("heat stroke symptoms", ""), ("pes nedýchá", ""), ("choke on a petrol engine", ""),
 ("otrava oxidem uhelnatým", ""), ("Jak rozdělat oheň bez sirek?", ""), ("How to purify water?", ""), ("krvácení dásní", ""),
 ("jak dlouho se vaří brambory", ""), ("duše a tělo", ""), ("Jak se léčí angína?", ""), ("usekl jsem si palec, prst visí", "bleeding/cs"), ("Jak uříznout prkno?", ""),
]
bad = 0
for q, want in OK:
    got = " ".join(f"{i}/{l}" for i, l in C.match(q))
    if got != want:
        bad += 1; print(f"WRONG  {q!r}: {got or '-'}  expected {want or '-'}")
print(f"{len(OK)} questions, {bad} wrong")
if "-v" in sys.argv:
    for f in sorted(glob.glob(os.path.join(R, "tests/m2/questions*.json"))):
        d = json.load(open(f)); d = d.get("questions", d) if isinstance(d, dict) else d
        for x in d:
            q = x.get("q") or x.get("question")
            if q and C.match(q):
                print(os.path.basename(f), x.get("id"), q, C.match(q))
sys.exit(1 if bad else 0)
