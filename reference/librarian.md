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

## Health questions: quoted, not written

On the 12 Czech hold-out questions, all medical, the 2B model's own answers were sometimes dangerous: appendicitis was
answered with the symptoms of colitis, and the stroke answer named no signs to look for. So since 2026-12-15 health
questions get no written answer. The librarian shows up to three passages word for word, with their title, and prefers the
part of the article that fits the question (symptoms, first aid, dose). Passages about another medicine are pushed down
when someone asks for a dose.

A question counts as a health question by its words, or when the passages come from medical books.

Checked by reading every result (26 health questions in two sets that weren't used for tuning at first; some were used for
fixes afterwards, so they no longer count as unseen):

- Fixed: appendicitis, stroke, dog bite, swallowed battery, and a paracetamol question that showed another medicine's dose.
- Still poor: "how do you perform CPR" opens with a rare variant (CPR on someone lying face down), "how do I stop severe
  bleeding from a leg wound" shows internal bleeding, and "how do I recognise a heart attack" gives hospital tests rather
  than what a person feels. The quick cards below now appear above these results.
- **Quick cards** (CPR, severe bleeding, heart attack, choking, stroke; Czech and English) are found by keywords, without AI,
  and shown at once. Text: `config/quickcards.json`, copied word for word; titles, headings and [square brackets] are ours.
  After any edit run `tools/check-cards.py` (compares with the sources, needs internet) and `tests/m2/test_cards.py`
  (which questions show which card), then read the card. On the drive it goes to `quickcards/cards.json`.
- Sometimes a question that isn't about health is labelled as one. It then shows article text instead of an answer.
- Median time about 27 seconds on a 4-core CPU, against about 60 before.

Long articles used to be slow, so only the 40 most promising passages are now compared by meaning.

**Never ship a change to search or prompts without running the tests, and read every health result yourself.** Number
scores miss the dangerous ones: a wrong article with a source link counts as "found with citation".
