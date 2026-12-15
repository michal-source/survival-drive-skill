# What works and what doesn't (2026-12-15)

| Part | State |
|---|---|
| Content catalogue, profiles, download queue, checksums, resumable downloads, updates with approval | works, in daily use on one machine |
| Search indexes, librarian (web page, sources, Czech and English) | works; answer quality see `librarian.md` |
| Emergency quick cards (five, Czech and English) | works; text checked word for word against the sources with `tools/check-cards.py`; not reviewed by a medical professional |
| Linux launcher `drive/start.sh` | works in the test VM |
| Live system (graphical kiosk and keyboard-only text mode) | image builds; boots in QEMU with UEFI Secure Boot and legacy BIOS; **never tested on real hardware** |
| Writing the live system to the real disk | **not built** (only test disk images) |
| Copying the programs, models and index settings onto the drive (`bin/linux-x86_64/`, `models/`, `index/topics.json`, `index/cs-terms.json`, `quickcards/cards.json`) | **manual**, no script yet |
| Windows and macOS launchers | **not built** |
| Automatic choice of the larger models (4B, 9B, MedGemma) and use of a graphics card | **not built**; only 0.8B and 2B are chosen, by free memory |
| Cloning a drive (`clone.sh`) | **not built** |
| Creating a new updating machine from the drive | **not built**; the file list it needs (`manifest.json`) is already on the drive |
| Regular update checks | **by hand**: `tools/update.sh --check`; no schedule yet |
| Search inside PDF collections (zimgit books, manuals) | **not built**; readable, not searchable |
| Setup on a machine other than the original | **not tested yet** |

Until those exist, anyone can still read the content: the data partition is exFAT, and the free Kiwix app opens
the `.zim` files on Windows, macOS, Linux and phones.
