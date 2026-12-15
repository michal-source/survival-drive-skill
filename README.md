# survival-drive-skill

A [Claude Code](https://claude.com/claude-code) skill that helps you build an offline library on a USB disk:
Wikipedia, medicine, repair, food and survival content, with a small local AI librarian that answers questions
and shows its sources. No internet needed once it's filled.

> **This is work in progress.** The boot system has only run in a virtual machine, and there are no Windows or macOS
> launchers yet. See [what works](reference/status.md).
>
> **Not medical advice.** The librarian is a small model and can be wrong. Read the source article it shows. In an
> emergency, call emergency services if you can.

## Install
```bash
git clone REPOSITORY_URL ~/.claude/skills/survival-drive
```
Then tell Claude Code: "help me build a survival drive".

You need an Ubuntu 26.04 computer that can run for days, and a USB disk of 256 GB or more **that may be erased**.

## What's inside
- `SKILL.md`, `reference/`: the guide Claude follows
- `template/`: the tools (download queue, index builder, librarian, live system builder)

The repo contains no library content, only the addresses of the original sources.

## Licence
[MIT](LICENSE) for the files in this repo. The content, AI models and programs it downloads have their own licences:
see `licence` for each item in `template/config/items.json`.
