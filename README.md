# Survival Drive

**A library for when the internet is gone.** Survival Drive turns a USB disk into an offline copy of the knowledge
you'd miss most: Wikipedia, medicine, repair guides, food, water, energy, textbooks and a hundred thousand books.
A small AI librarian runs from the same disk. You ask a question, it finds the right article and links to it.

![A health question, answered with the article's own text](images/librarian.png)
*Article text in the picture: Wikipedia contributors, CC BY-SA.*

**Jump to:** [What you get](#what-you-get) · [How it works](#how-it-works) · [What's in the library](#whats-in-the-library) ·
[Updating](#updating) · [Getting started](#getting-started) · [Known gaps](#known-gaps) · [Similar projects](#similar-projects)

This repo is a [Claude Code](https://claude.com/claude-code) skill: Claude guides you through building your own drive.
It contains the tools and the list of sources, not the content. You download that yourself, straight from the publishers.

> **Work in progress.** Labels below: ✅ works · 🧪 works in a virtual machine, not yet tried on real hardware · 🚧 planned, not built.
>
> **Not medical advice.** See [Health questions](#health-questions).

## What you get

| | Feature | Status |
|---|---|---|
| 📚 | Offline library with word search, readable on any computer with the free [Kiwix](https://kiwix.org) app | ✅ |
| 🔎 | Ask in your own words, in Czech or English; every result links to its source | ✅ |
| 🚑 | **Emergency quick cards** for CPR, severe bleeding, heart attack, choking and stroke, shown at once, before any search | ✅ |
| 🖥️ | **Run it live:** boot a PC from the drive into its own Linux, with a simple browser screen or keyboard-only text mode | 🧪 |
| ▶️ | **Run it as an app** on Linux, without rebooting | 🧪 |
| ▶️ | Run it as an app on Windows and macOS | 🚧 |
| 🧠 | Picks an AI model that fits the computer | ✅ two models, by free memory · 🚧 larger ones |
| 🔄 | Updates only what has a new version, and only after you approve | ✅ |
| 💾 | **Clones itself** to another disk, with no internet | 🚧 |
| 🏭 | **Creates a new updating machine** from the drive alone | 🚧 |

**No mouse or graphics needed.** The live system also has a text mode that works with just a keyboard:

![Text mode menu](images/text-mode.png)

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
| more, or a graphics card | Qwen3.5 4B, 9B | 🚧 on the drive, not chosen automatically yet |

On a four-core mini PC with no graphics card, expect about 30 seconds for a health question and 45 for others.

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
| Books | Project Gutenberg, Wikisource, children's picture books |

The full list, with the licence of every item, is in [`template/config/items.json`](template/config/items.json). Most of it
comes from the [Kiwix library](https://library.kiwix.org). You can add your own manuals and books; they stay private.

## Updating

The **updating machine** is an always-on Linux PC with internet that the drive is plugged into. A small one is enough.

- **The drive knows what it holds.** A file list on it records the version, size and checksum of every item.
- **Only new versions are downloaded.** The machine compares that list with the sources and shows you what changed.
- **Nothing changes without your yes.** The old version is removed only after the new one passed its checksum.
- **It survives interruptions.** Downloads continue after a restart and can have a speed limit.

Because the file list is on the drive, not on the machine, the machine can be replaced.

🚧 **Next goal: a drive that can rebuild everything.** The drive will carry its own tools, so that any Linux PC, or the drive
booted live, can become a new updating machine, and any disk can become a copy, without this repo or the internet.
Copies for other people will leave out your private files and anything whose licence doesn't allow sharing.

A download that stops, because of a reboot, no internet or a busy server, continues by itself. Failed ones are tried again for days.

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
- **It rarely says "I don't know" on its own.** For a question the library can't answer, it may show loosely related articles.
- **Czech questions often lead to English text**, because most first-aid articles are in English.
- **Only five emergencies have a quick card.** For anything else, the article found may not be the best one.
  No medical professional has reviewed the cards. Learn first aid before you need it.
- **Only tried on one machine.** Nobody has set it up from scratch on a second computer yet.
- **One map only.** The catalogue has an offline street map of Czechia, Slovakia and Austria; other regions need adding.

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

What we focus on: health questions answered with original text, Czech, weak computers, and a drive that will be able to
copy and rebuild itself.

## What's inside
- `SKILL.md` and `reference/`: the guide Claude follows
- `template/`: the tools: download queue, updater, index builder, librarian, live system builder

## Licence
[MIT](LICENSE) for the files in this repo, **except** the first-aid text in `template/config/quickcards.json`, which keeps the
licence of its sources: CC BY-SA (WikiSkripta, MDWiki, Czech Wikipedia), Open Government Licence v3.0 (NHS; contains public
sector information licensed under it) or public domain (US government). Each card names its sources. The content, AI models and programs it downloads have their own licences:
see `licence` for each item in `template/config/items.json`.
