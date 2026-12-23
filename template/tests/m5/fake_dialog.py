#!/usr/bin/env python3
"""Stand-in for `dialog` in tests: answers from the file in $DIALOG_ANSWERS, one line per question.
Line: "RC" or "RC =TEXT" (choose the menu entry whose text contains TEXT). --infobox needs no answer.
Every call is logged to $DIALOG_ANSWERS.log."""
import os, sys
a = sys.argv[1:]
log = open(os.environ["DIALOG_ANSWERS"] + ".log", "a")
log.write(repr(a) + "\n")
if "--infobox" in a:
    sys.exit(0)
lines = open(os.environ["DIALOG_ANSWERS"]).read().splitlines()
if not lines:
    log.write("NO ANSWER LEFT\n"); sys.exit(1)
open(os.environ["DIALOG_ANSWERS"], "w").write("\n".join(lines[1:]) + ("\n" if lines[1:] else ""))
rc, _, want = lines[0].partition(" ")
if want.startswith("=") and "--menu" in a:
    i = a.index("--menu") + 5                       # --menu TEXT H W MENU-H, then tag/item pairs
    pairs = list(zip(a[i::2], a[i + 1::2]))
    tag = next(t for t, item in pairs if want[1:] in item)
    sys.stderr.write(tag); log.write(f"-> {tag}\n")
sys.exit(int(rc))
