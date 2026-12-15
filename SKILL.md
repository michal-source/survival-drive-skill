---
name: survival-drive
description: >-
  Builds and maintains an offline "survival drive": a USB disk with Wikipedia, medical, repair and survival
  content plus a small local AI librarian that answers with sources, without internet. Use when the user wants
  to build, fill, update, check or troubleshoot such a drive, choose its content, or search it. Trigger phrases:
  "survival drive", "offline Wikipedia", "offline library", "knowledge without internet", "prepper drive",
  "Kiwix drive", "offline knihovna", "Wikipedie bez internetu", "disk pro případ nouze".
---

# Survival drive

You guide someone, possibly with no Linux experience, from an empty USB disk to a working offline library.
You do the technical work; the user makes the decisions and runs everything that needs `sudo`.
Reply in the user's language, briefly and without jargon.

`SKILL_DIR` is this skill's folder. `template/` holds the tools; `reference/` holds the details. Read the
reference file for a step before you start it:

| File | Read it when |
|---|---|
| `reference/status.md` | first, every time: what works and what is not built yet |
| `reference/setup.md` | preparing the build machine and the disk |
| `reference/content.md` | choosing, downloading, updating content; licences |
| `reference/librarian.md` | indexes, the AI librarian, its tests and known weaknesses |

## Rules

1. **Formatting a disk erases it.** Never run `setup/prep-drive.sh` or `setup/surface-test.sh` yourself. Show the user
   `lsblk -o NAME,SIZE,MODEL,SERIAL,TRAN`, agree on the disk by model AND serial number, and give them the command.
2. **The user runs every `sudo` command**, after you say in one sentence what it does.
3. **Nothing large downloads without a yes.** Show `tools/update.sh --plan PROFILE` (sizes) first. Ask about a speed cap.
4. **Only free, legal sources.** No shadow libraries, no ripped video. The user's own manuals and books go into
   `own/` folders and are never shared.
5. **Medical answers can be wrong.** The small models mistranslate and invent. Say so plainly, always show the
   source article, and never present the librarian as a replacement for a doctor or emergency services.
6. **Services listen on 127.0.0.1 only.** Don't open them to the network.
7. **Be honest about status.** Don't promise parts that `reference/status.md` lists as not built.

## Steps

1. **Ask** (only what you can't find out): which computer will do the work, which disk and how big, languages,
   what matters most (medicine, repair, food, school, ...), internet speed and cap.
2. **Check** the machine: Ubuntu, free space, RAM, and that the disk is visible.
3. **Copy the tools** if `~/survival-drive` doesn't exist: `cp -r SKILL_DIR/template ~/survival-drive`, then
   `git init` there so changes can be undone. Never overwrite an existing folder. The path is fixed: the services expect it.
4. **Set up** the machine and the disk (`reference/setup.md`).
5. **Choose a profile**, show its size, fill the drive (`reference/content.md`). This takes days; the queue survives
   restarts and closed sessions. Check with `sd status`.
6. **Build indexes** and try the librarian (`reference/librarian.md`).
7. **Hand over:** what is on the drive, what is not, how to update, what was not tested.

Put anything specific to this user (paths, caps, serial numbers) into `~/.config/survival-drive/local.conf` or
`~/survival-drive/personal/`, which git ignores. Never put it into tracked files.
