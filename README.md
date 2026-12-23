# Survival Drive

**A library for when the internet is gone.** Survival Drive turns a USB disk into an offline copy of the knowledge
you'd miss most: Wikipedia, medicine, repair guides, food, water, energy, textbooks and a hundred thousand books.
A small AI librarian runs from the same disk. You ask a question, it finds the right article and links to it.

![A health question, answered with the article's own text](images/librarian.png)
*Article text in the picture: Wikipedia contributors, CC BY-SA.*

**Jump to:** [What you get](#what-you-get) · [Using the drive](#using-the-drive) · [How it works](#how-it-works) ·
[What's in the library](#whats-in-the-library) · [Updating](#updating) · [Copies](#copies) · [Getting started](#getting-started) ·
[Known gaps](#known-gaps) · [Similar projects](#similar-projects)

This repo is a [Claude Code](https://claude.com/claude-code) skill: Claude guides you through building your own drive.
It contains the tools and the list of sources, not the content. You download that yourself, straight from the publishers.

> **Work in progress.** Labels below: ✅ works · 🧪 works in a test (virtual machine, or Wine for Windows), not yet tried on real hardware · 🚧 planned, not built.
>
> **Not medical advice.** See [Health questions](#health-questions).

## What you get

| | Feature | Status |
|---|---|---|
| 🧭 | **One start menu:** find information, update the drive, copy the drive, set up an updating computer | ✅ |
| 📚 | Offline library with word search, readable on any computer with the free [Kiwix](https://kiwix.org) app | ✅ |
| 🔎 | Ask in your own words, in Czech or English; every result links to its source | ✅ |
| 🚑 | **Emergency quick cards** for CPR, severe bleeding, heart attack, choking and stroke, shown at once, before any search | ✅ |
| 🖥️ | **Run it live:** boot a PC from the drive into its own Linux, with a simple browser screen or keyboard-only text mode (`setup/write-live.sh` puts it on the drive) | 🧪 |
| ▶️ | **Run it as an app** on Linux, without rebooting or installing anything | 🧪 |
| ▶️ | Run it as an app on Windows and macOS, with programs carried on the drive | 🧪 built; not yet tried on a real Windows PC or any Mac |
| 🧠 | Picks an AI model that fits the computer: 0.8B, 2B, and 4B or 9B on strong PCs and Apple silicon | ✅ 0.8B, 2B · 🧪 4B, 9B (chosen by rule, not yet tried on such a PC) |
| 🖨️ | **Printable binder:** the quick cards and about 45 first-aid, water and hygiene articles, word for word, for A4 | ✅ |
| 🔄 | Updates only what has a new version, and only after you approve | ✅ |
| 💾 | **Copies itself** to another disk, with no internet, from Linux or Windows | 🧪 |
| 🏭 | **Sets up a new updating computer** from the drive alone (Ubuntu) | 🧪 |

**No mouse or graphics needed.** The live system also has a text mode that works with just a keyboard:

![Text mode menu](images/text-mode.png)

## Using the drive

Plug it into any computer and double-click the start file for that system:

| System | Start file |
|---|---|
| Windows | `start.bat` (a black window opens; keep it open) |
| Mac | `start.command` (Terminal opens; keep it open) |
| Linux | `start.sh` (right-click › Run as a program) |

Nothing is installed: the programs run from the drive. The browser opens on a menu with four buttons:

1. **Find information:** ask the librarian or browse the library. Also there: the emergency quick cards, the **printable
   binder** and **what the library lacks** (collections not on this drive, and its known limits).
2. **Update the drive:** on the updating computer, choose how much content the drive holds (it works out each size and
   whether it fits), follow the downloads and retry failed ones, see new versions and approve them.
3. **Copy this drive:** onto another plugged-in disk, for yourself or to give away.
4. **Set up an updating computer:** turn this Ubuntu PC into the one that keeps the drive up to date.

Copying works on Linux and Windows; updating needs Ubuntu. Elsewhere those buttons are greyed out and say why.
`START-HERE.txt` on the drive explains the same in Czech and English. If none of it works, the Kiwix app opens the library too.

## How it works

```
 sources ──► updating machine ──► the drive ──► any computer
 (Kiwix,     downloads, checks,   library,      boot it, or start
  Hugging    builds indexes       indexes,      it as an app
  Face)      (needs internet)     AI models     (no internet)
```

**Asking a question**
1. A small AI model works out the topic and good search words.
2. Three searches run together: words, article titles (also with Czech word endings), and meaning.
3. The best passages are picked from the articles found.
4. The model writes a short answer from those passages, with numbered links. Without enough memory for a model, you still get the search.

**Indexes.** Searching by meaning needs an index, built in advance by the updating machine. *Light* indexes hold one entry
per article, for big collections. *Full* ones hold one per paragraph, for the most important. They're stored on the drive,
so searching is quick on a weak computer too.

**AI models.** The drive carries several, so it runs on an old laptop and can use a strong PC:

| Free memory | Model | Status |
|---|---|---|
| under 1.5 GB | none, search only | ✅ |
| 1.5 GB | Qwen3.5 0.8B | ✅ |
| 3 GB | Qwen3.5 2B | ✅ |
| 4.5 GB and about 12 CPU threads, or a Mac with Apple chip | Qwen3.5 4B | 🧪 |
| 9 GB and about 24 threads, or a Mac with Apple chip and 8 GB | Qwen3.5 9B | 🧪 |

On a four-core mini PC with no graphics card, expect about 30 seconds for a health question and 45 for others. The bigger
models are chosen only where they answer about as fast: on that mini PC the 4B reads 2.6 times and writes 2.1 times slower
than the 2B. `SD_MODEL=0.8B|2B|4B|9B|none` overrides the choice.

### Health questions
Small AI models get medical facts wrong. In our tests one described the wrong illness. So for health questions the
librarian **doesn't write an answer: it shows the exact text of the articles**. It can still find the wrong article, so
check that the title matches your problem. For five emergencies a fixed **quick card** comes first, copied word for word from
NHS, US government and wiki sources. In an emergency, call emergency services if you can.

## What's in the library

You pick a size. Sizes are for content alone, as of December 2026:

| Profile | Content | Adds |
|---|---|---|
| `lite` | ~85 GB | Wikipedia without pictures, medicine, disaster preparedness, water, food, repair, army manuals, knots |
| `core-1tb` | ~195 GB | Wikipedia with pictures, practical Q&A, energy, radio, cars, larger AI models |
| `hdd-1tb` | ~700 GB | books, textbooks, school, dictionaries, travel, children's books |
| `full-2tb` | ~815 GB | Stack Overflow |

Recommended sources, all free to download from their publishers or the Kiwix project:

| Topic | Sources |
|---|---|
| General | Wikipedia (English, Czech, German) |
| Medicine | MedlinePlus, MDWiki, WikiMed, WikiSkripta (Czech), military medicine manuals, Medical Sciences Q&A, WikiVet (animals) |
| Water, food, garden | zimgit water and food libraries, USDA Guide to Home Canning, Public Domain Recipes, Gardenology, cooking and gardening Q&A |
| Repair and building | iFixit, home improvement, woodworking, bicycle and car Q&A |
| Energy and technology | Appropedia, Energypedia, Low-tech Magazine, electronics and amateur radio Q&A |
| Preparedness | Ready.gov, CD3WD, US Army manuals, Post-Disaster Library, knots, outdoors Q&A |
| School | Khan Academy, LibreTexts, PhET simulations, Wikibooks, Wikiversity |
| Books | Project Gutenberg, Wikisource, children's picture books, freely licensed Czech e-books from the Municipal Library of Prague |

The full list, with the licence of every item, is in [`template/config/items.json`](template/config/items.json). Most of it
comes from the [Kiwix library](https://library.kiwix.org). You can add your own manuals and books; they stay private.

## Updating

The **updating machine** is an always-on Linux PC with internet that the drive is plugged into. A small one is enough.

- **The drive knows what it holds.** A file list on it records the version, size and checksum of every item.
- **Filling a new drive is a choice in the menu.** Pick a size; only what is missing is downloaded.
- **Only new versions are downloaded.** Once a week the machine compares that list with the sources and shows you what changed.
- **Nothing changes without your yes.** The old version is removed only after the new one passed its checksum.
- **It survives interruptions.** Downloads continue after a restart and can have a speed limit.

Because the file list is on the drive, not on the machine, the machine can be replaced: the drive carries its own tools
(`builder/`), and menu button 4 turns any Ubuntu PC with internet into the new updating computer, without this repo. It asks
for the computer's password once, through the system's own dialog. Only one computer updates a drive; taking over is a
separate, confirmed step.

A download that stops, because of a reboot, no internet or a busy server, continues by itself. Failed ones are tried again for days.

## Copies

Menu button 3 copies the drive onto another disk, file by file, checking every file against its checksum as it goes.
You choose a size (small, medium, large or everything, whatever fits) and who it is for:

- **For you:** everything, including your own manuals and books.
- **For someone else:** leaves out your private folders, your house and car manuals, and anything whose licence doesn't
  allow passing it on. The list of what was left out is shown before copying.

The live system's keyboard-only text mode can copy the drive too (menu **K**).

A copy carries the start files, the programs and the tools, so it can make further copies and set up its own updating
computer. It also carries the source code of the GPL programs on it (`bin/sources/`, about 110 MB), so it can be passed
on as their licence asks. Interrupted copies continue where they stopped; running it again later brings an older copy up to date.

**Tested end to end** in a fresh Ubuntu virtual machine (`template/tests/m5/vm_e2e.sh`): start from a drive, copy it for
someone else through the menu, start from the copy, and set up an updating computer from the copy's menu. The new
updating computer takes its programs and search model from the drive; only system and Python packages come from the internet.

## Getting started

You need an Ubuntu 26.04 PC that can run for days and a USB disk of 256 GB or more **that may be erased**.

```bash
git clone REPOSITORY_URL ~/.claude/skills/survival-drive
```
Then tell Claude Code: **"Help me build a survival drive."** Claude asks what matters to you, shows the sizes and asks
before anything large is downloaded. You run every command that needs administrator rights yourself.

So far this has been set up on one machine only. Details: [what works and what doesn't](reference/status.md).

## Known gaps

Better to know these before you need the drive:

- **Scanned PDFs can't be searched.** Text inside PDFs is searched and quoted with page numbers, but pages that are only
  pictures (many flyers, some old manuals) are not read. The US Army manuals are searched by words only, without
  meaning search, to keep memory low.
- **Answers take about a minute** on a spinning USB disk with an ordinary laptop; an SSD is much faster.
- **"I don't know" isn't perfect.** When nothing fits, it says so; when something loosely related exists, it may show that instead.
- **Czech questions often lead to English text**, because most first-aid articles are in English.
- **Only five emergencies have a quick card.** For anything else, the article found may not be the best one.
  No medical professional has reviewed the cards. Learn first aid before you need it.
- **Only tried on one machine.** Nobody has set it up from scratch on a second computer yet.
- **One map only.** The catalogue has an offline street map of Czechia, Slovakia and Austria; other regions need adding.
- **Windows and Mac are untested on real computers.** The Windows parts were tested under Wine, the Mac parts not at all.
  macOS may refuse the start file the first time (right-click › Open). Copying from a Mac isn't built yet.
- **Booting a computer from a copy isn't ready.** A copy has the library and the start files, not yet the live system.

How it was tested, with all the weak results: [librarian.md](reference/librarian.md).

## Similar projects

Good work by others. One of them may suit you better:

| Project | Choose it if you want |
|---|---|
| [Kiwix](https://kiwix.org) | just an offline Wikipedia on a phone or computer |
| [Internet-in-a-Box](https://github.com/iiab/iiab) | a Raspberry Pi that serves a library over Wi-Fi |
| [Lastbook](https://github.com/Immortal-Protocols/lastbook) | a ready-made app for Mac or Windows |
| [Svalbard](https://github.com/pkronstrom/svalbard) | a USB drive with maps and many tools, for Mac and Linux |
| [refugiOS](https://github.com/Ganso/refugiOS) | a ready-made bootable USB in Spanish or English |
| [Apocalypse Drive](https://github.com/hratterman/apocalypse-drive) | an app with a setup wizard, for all three systems |

What we focus on: health questions answered with original text, Czech, weak computers, and a drive that copies itself
and sets up its own updating computer.

## What's inside
- `SKILL.md` and `reference/`: the guide Claude follows
- `template/`: the tools: download queue, updater, index builder, librarian and start menu, copy tool, start files and
  the programs list for Windows/Mac/Linux (`config/programs.json`), live system builder

## Licence
[MIT](LICENSE) for the files in this repo, **except** the first-aid text in `template/config/quickcards.json`, which keeps the
licence of its sources: CC BY-SA (WikiSkripta, MDWiki, Czech Wikipedia), Open Government Licence v3.0 (NHS; contains public
sector information licensed under it) or public domain (US government). Each card names its sources. The content, AI models and programs it downloads have their own licences:
see `licence` for each item in `template/config/items.json`; the programs carried on the drive are listed in
`template/config/programs.json` (Kiwix: GPL-3, llama.cpp: MIT, Python: PSF, numpy: BSD); the drive carries the source
code of the GPL and LGPL parts in `bin/sources/`.
