# What works and what doesn't (2026-12-23)

| Part | State |
|---|---|
| Content catalogue, profiles, download queue, checksums, resumable downloads, updates with approval | works, in daily use on one machine |
| Search indexes, librarian (web page, sources, Czech and English) | works; answer quality see `librarian.md` |
| Emergency quick cards (five, Czech and English) | works; text checked word for word against the sources with `tools/check-cards.py`; not reviewed by a medical professional |
| Start menu (find information, update, copy, set up an updating computer) | works |
| Linux launcher `start.sh` | works in a fresh Ubuntu VM with nothing installed (`tests/m5/vm_launcher.sh`), also from a drive mounted noexec |
| Live system (graphical kiosk and keyboard-only text mode) | image builds; boots in QEMU with UEFI Secure Boot and legacy BIOS; **never tested on real hardware** |
| Writing the live system to the real disk | **not built** (only test disk images) |
| Programs on the drive for Windows, macOS and Linux (`bin/<system>/`) | `tools/fetch-programs.py`, pinned in `config/programs.json`; the start files at the drive's top come from `tools/push-builder.sh` |
| Index settings and cards on the drive (`index/topics.json`, `index/cs-terms.json`, `quickcards/cards.json`) | **manual**, no script yet |
| Windows and macOS launchers (`start.bat`, `start.command`) | built; **never tried on a real Windows PC or any Mac**. Windows parts tested under Wine, macOS not at all |
| Automatic choice of the larger models (4B, 9B, MedGemma) and use of a graphics card | **not built**; only 0.8B and 2B are chosen, by free memory |
| Copying a drive (`bin/sd-clone`, menu button 3) | works on Linux; on Windows tested under Wine (`tests/m5/wine_copy.sh`); not built for macOS. Copies to give away carry GPL programs without their source yet |
| Setting up a new updating computer from the drive (`setup/updating-machine.sh`, menu button 4) | works in a fresh Ubuntu VM, also from a copy (`tests/m5/vm_e2e.sh`); asks for the password once through pkexec |
| Regular update checks | **by hand**: menu "Check now" or `tools/update.sh --check`; no schedule yet |
| Search inside PDF collections (zimgit books, manuals) | works for PDFs with text; scanned pages are not read |
| Setup on a machine other than the original | tested only in fresh VMs, not yet on a second real computer |

Whatever isn't working on a computer, anyone can still read the content: the data partition is exFAT, and the free Kiwix app opens
the `.zim` files on Windows, macOS, Linux and phones.
