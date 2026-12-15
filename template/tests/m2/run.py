#!/usr/bin/env python3
"""M2 tests. Needs the librarian services up (bin/sd-librarian) and content on the drive.

  run.py gate      T2.2/T2.3  search gate: top-5 hit rate per setup A/B/C, EN and CS separately
  run.py answers   T2.4/T2.5/T2.6  full answers: citations, not-found honesty, timing
  run.py noai      T2.9  answers with the model stopped (start sd-librarian --no-ai first)
Results go to tests/m2/results-<name>.json; the summary is printed.
A question counts only if at least one expected article exists on the drive ("answerable").
"""
import json, os, statistics, sys, time, urllib.parse
R = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(R, "app"))
from librarian import Librarian, http_get  # noqa: E402

DATA = os.environ.get("DATA_DIR", "/mnt/SURVIVAL_DATA")
# optional 2nd argument: another question file, e.g. questions-holdout-cs.json
QF = sys.argv[2] if len(sys.argv) > 2 else "questions.json"
QS = json.load(open(os.path.join(R, "tests", "m2", QF)))
lib = Librarian(DATA, topics=os.path.join(R, "config", "topics.json"))


def norm(t):
    return " ".join(t.lower().replace("_", " ").split())


def exists(title):
    """Is an article with this title in any content file? (kiwix suggest = title index)"""
    for b in lib.books.values():
        q = urllib.parse.urlencode({"content": b["stem"], "term": title, "count": 5})
        try:
            if any(norm(x.get("value", x.get("label", ""))) == norm(title)
                   for x in json.loads(http_get(f"{lib.kiwix}/suggest?{q}"))
                   if x.get("kind") != "pattern"):      # "search for <term>" entry, always present
                return True
        except Exception:
            pass
    return False


def hit(arts, expect):
    e = {norm(x) for x in expect}
    return any(norm(a["title"]) in e or norm(urllib.parse.unquote(a["path"]).split("/")[-1]) in e for a in arts)


def save(name, data):
    if QF != "questions.json":
        name += "-" + QF.removeprefix("questions-").removesuffix(".json")
    json.dump(data, open(os.path.join(R, "tests", "m2", f"results-{name}.json"), "w"), indent=1, ensure_ascii=False)


def gate():
    rows = []
    for q in QS["questions"]:
        ok = [t for t in q["expect"] if exists(t)]
        row = {"id": q["id"], "lang": q["lang"], "q": q["q"], "answerable": bool(ok), "on_drive": ok}
        if ok:
            plan = lib.plan(q["q"]); row["plan"] = plan
            for s in "ABC":
                t = time.time(); arts = lib.find_articles(q["q"], plan, s)
                row[s] = {"hit": hit(arts, q["expect"]), "top5": [a["title"] for a in arts],
                          "s": round(time.time() - t, 1)}
        rows.append(row); print(q["id"], {s: row[s]["hit"] for s in "ABC"} if ok else "not on drive", flush=True)
    summ = {}
    for lang in ("en", "cs", "all"):
        rs = [r for r in rows if r["answerable"] and (lang == "all" or r["lang"] == lang)]
        summ[lang] = {"n": len(rs), **{s: round(100 * sum(r[s]["hit"] for r in rs) / max(len(rs), 1))
                                         for s in "ABC"}}
    save("gate", {"summary": summ, "rows": rows}); print(json.dumps(summ))


def answers(name="answers"):
    rows = []
    for q in QS["questions"] + QS.get("not_found", []):
        r = lib.ask(q["q"])
        cited = sorted(set(int(n) for n in __import__("re").findall(r"\[(\d)\]", r["answer"])))
        rows.append({"id": q["id"], "q": q["q"], "found": r["found"], "ai": r.get("ai"),
                     "answer": r["answer"], "cited": cited, "n_sections": len(r["sections"]),
                     "sources": [f"{s['title']} — {s['section']}" for s in r["sections"]],
                     "top_score": r["sections"][0]["score"] if r["sections"] else None,
                     "total_s": r["timing"]["answer"], "timing": r["timing"]})
        print(q["id"], rows[-1]["found"], rows[-1]["total_s"], "s", rows[-1]["answer"][:90].replace("\n", " "), flush=True)
    ts = [r["total_s"] for r in rows]
    summ = {"median_s": statistics.median(ts), "max_s": max(ts),
            "found_with_citation": sum(1 for r in rows if r["found"] and r["cited"]),
            "found": sum(1 for r in rows if r["found"]),
            "not_found_honest": sum(1 for r in rows if r["id"].startswith("nf") and not r["found"]),
            "not_found_total": len(QS.get("not_found", []))}
    save(name, {"summary": summ, "rows": rows}); print(json.dumps(summ))


if __name__ == "__main__":
    {"gate": gate, "answers": answers, "noai": lambda: answers("noai")}[sys.argv[1]]()
