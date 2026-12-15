# Indexes and the librarian

`sd-update index-missing` queues an index for each installed book. `light` = one vector per article, `full` = one per
passage. A 4-core mini PC does about 10 passages a second: small books take minutes, WikiSkripta 3.5 hours, English
Wikipedia would take days. `sd log ID` shows progress; the printed ETA is unreliable.

Run it with `sd-librarian` (needs `sd-kiwix` running) and open http://127.0.0.1:8080.

How a question is answered: the model picks topics and translates, Kiwix word search + title search by word stem +
vector search find articles, the best three passages go to the model, and it answers from them with [numbers].
Czech questions search Czech books with the user's own words, because translation by a small model is unreliable.
`config/cs-terms.json` lists words it gets dangerously wrong ("angína" is tonsillitis, not angina). Add to it.

## Tests
`tests/m2/run.py gate` measures search, `answers` measures answers. `questions-holdout-cs.json` is a hold-out: never
tune on it. A hit needs the exact expected article title, so a good article under another name counts as a miss.

Results on 2026-12-15 (Qwen3.5 2B on a 4-core CPU; medical + practical books, no general Wikipedia yet):

| Questions | Exact expected article in the top 5, best setup |
|---|---|
| English (12) | 9 |
| Czech, used for tuning (10) | 3 (0 before title search) |
| Czech, hold-out (12) | 8 |

Many misses were the right topic under another title, so real results are better than the table.

**The written answers are the weak part.** On the 12 hold-out medical questions the 2B model took about a minute each
and always cited sources, but several answers were unusable or dangerous: appendicitis was answered with the symptoms
of colitis, "how do I recognise a heart attack" got a description of dead tissue, and the stroke answer never named the
signs to look for. Treat the librarian as a way to find the right article, not as the answer.

**Never ship a change to search or prompts without running both, and read the medical answers yourself.**
