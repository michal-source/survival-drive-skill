#!/bin/bash
# test_clone.sh: sd-clone on a small made-up drive in a temp folder (spec T5.2, T5.3, T8.8). No real drive touched.
set -u
R=$(cd "$(dirname "$0")/../.." && pwd); PY=${PY:-$R/vendor/pyenv/bin/python}; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
H=manuals/home; OV=oven   # the user's house manuals: never in shareable copies
S=$T/src; D=$T/copy; mkdir -p "$S/$H/$OV" "$S"/{zim,models,index/a_2026-01.light,index/b_2026-01.light,manuals/general,manuals/cars/car1/own,books/own,quickcards,staging} "$D"
ok=0; bad=0; check() { if eval "$2"; then echo "ok   $1"; ok=$((ok+1)); else echo "FAIL $1"; bad=$((bad+1)); fi; }
$PY - "$S" <<'Z'
import os, sys, libzim.writer as w
class P(w.Item):
    def __init__(s, n): s.n = n
    def get_path(s): return "index.html"
    def get_title(s): return s.n
    def get_mimetype(s): return "text/html"
    def get_contentprovider(s): return w.StringProvider(f"<html><body>{s.n} " + os.urandom(20000).hex() + "</body></html>")
    def get_hints(s): return {w.Hint.FRONT_ARTICLE: True}
for n in ("a", "b"):
    with w.Creator(f"{sys.argv[1]}/zim/{n}_2026-01.zim").config_indexing(False, "eng") as c:
        c.set_mainpath("index.html"); c.add_metadata("Title", n); c.add_metadata("Language", "eng"); c.add_item(P(n))
Z
head -c 100000 /dev/urandom > "$S/models/m.gguf"
echo vec > "$S/index/a_2026-01.light/docs.tsv"; echo vec > "$S/index/b_2026-01.light/docs.tsv"
echo pdf > "$S/$H/$OV/oven.pdf"; echo gen > "$S/manuals/general/obd.pdf"; echo own > "$S/manuals/cars/car1/own/w.pdf"
echo book > "$S/books/own/mine.epub"; echo '{}' > "$S/quickcards/cards.json"; echo half > "$S/staging/x.part"
$PY - "$S" <<'E'
import hashlib, json, os, sys
s = sys.argv[1]; sha = lambda p: hashlib.sha256(open(os.path.join(s, p), "rb").read()).hexdigest()
it = lambda f, k, sh: {"file": f, "kind": k, "size": os.path.getsize(os.path.join(s, f)), "sha256": sha(f), "version": "2026-01", "shareable": sh, "licence": "CC BY-SA" if sh else "personal use only"}
json.dump({"format": 1, "items": {"a": it("zim/a_2026-01.zim", "zim", True), "b": it("zim/b_2026-01.zim", "zim", False), "m": it("models/m.gguf", "model", True)}}, open(f"{s}/manifest.json", "w"))
json.dump({"areas": {"x": {"en": "x", "cs": "x", "items": ["a", "b"]}}, "fallback_items": ["b"]}, open(f"{s}/index/topics.json", "w"))
json.dump({"label": "SURVIVAL", "reserve_gb": 0.001, "created": "2026-01-01T00:00:00+01:00", "profile": "lite"}, open(f"{s}/.survival-drive.json", "w"))
E
C="$PY $R/bin/sd-clone --from $S"

out=$($C "$D" --shareable --dry-run 2>&1); check "dry run lists b as left out by licence" '[[ $out == *"b: licence"* ]]'
check "dry run writes nothing" '[ -z "$(ls -A "$D")" ]'
out=$($C "$D" --shareable 2>&1); rc=$?; check "shareable copy exits 0" '[ $rc = 0 ]' || echo "$out"
check "a and m copied" '[ -f "$D/zim/a_2026-01.zim" ] && [ -f "$D/models/m.gguf" ]'
check "b (personal licence) and its index not copied" '[ ! -e "$D/zim/b_2026-01.zim" ] && [ ! -e "$D/index/b_2026-01.light" ]'
check "own books, car own/ and house manuals not copied" '[ ! -e "$D/books/own" ] && [ ! -e "$D/manuals/cars/car1/own" ] && [ ! -e "$D/manuals/home" ]'
check "general manuals and cards copied, staging not" '[ -f "$D/manuals/general/obd.pdf" ] && [ -f "$D/quickcards/cards.json" ] && [ ! -e "$D/staging" ]'
check "copy manifest has a and m only" '[ "$($PY -c "import json;print(sorted(json.load(open(\"$D/manifest.json\"))[\"items\"]))")" = "['"'"'a'"'"', '"'"'m'"'"']" ]'
check "topics.json without b" '! grep -q "\"b\"" "$D/index/topics.json"'
check "library.xml lists a only" 'grep -q a_2026-01.zim "$D/zim/library.xml" && ! grep -q b_2026-01 "$D/zim/library.xml"'
out=$($PY "$R/bin/sd-verify" --data "$D" 2>&1); rc=$?; check "sd-verify passes on the copy" '[ $rc = 0 ]' || echo "$out"
out=$($C "$D" --shareable 2>&1); check "second run copies nothing" '[[ $out == *"of which 0.0 GB still to copy"* ]] && [[ $out != *"copied,"* ]]'

mkdir "$T/full"; out=$($C "$T/full" 2>&1); check "personal (non-shareable) copy includes b, house manuals and own/" '[ -f "$T/full/zim/b_2026-01.zim" ] && [ -f "$T/full/$H/$OV/oven.pdf" ] && [ -f "$T/full/books/own/mine.epub" ]'

mkdir "$T/other"; echo hi > "$T/other/photo.jpg"
out=$($C "$T/other" 2>&1); rc=$?; check "refuses a folder with other files" '[ $rc = 2 ] && [ "$(ls "$T/other")" = photo.jpg ]'
out=$($C "$S/zim" 2>&1); rc=$?; check "refuses a target inside the source" '[ $rc = 2 ]'

mkdir "$T/rot"; printf 'X' | dd of="$S/zim/a_2026-01.zim" bs=1 seek=1000 conv=notrunc status=none
out=$($C "$T/rot" --shareable 2>&1); rc=$?; check "damaged source file is reported, not copied" '[ $rc = 1 ] && [[ $out == *"SOURCE file is damaged"* ]] && [ ! -e "$T/rot/zim/a_2026-01.zim" ] && [ ! -e "$T/rot/zim/a_2026-01.zim.part" ]'

# a newer version replaces a on the source: the next run copies it and removes the old file from the copy
mv "$S/zim/a_2026-01.zim" "$S/zim/a_2026-02.zim"; $PY - "$S" <<'E'
import hashlib, json, os, sys
s = sys.argv[1]; m = json.load(open(f"{s}/manifest.json")); f = "zim/a_2026-02.zim"
m["items"]["a"].update(file=f, version="2026-02", sha256=hashlib.sha256(open(f"{s}/{f}", "rb").read()).hexdigest())
json.dump(m, open(f"{s}/manifest.json", "w"))
E
out=$($C "$D" --shareable 2>&1); check "update: new version copied, old removed" '[ -f "$D/zim/a_2026-02.zim" ] && [ ! -e "$D/zim/a_2026-01.zim" ]' || echo "$out"
echo "$ok passed, $bad failed"; [ $bad = 0 ]
