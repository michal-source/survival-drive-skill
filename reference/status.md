# What works and what doesn't (2026-12-23)

| Part | State |
|---|---|
| Content catalogue, profiles, download queue, checksums, resumable downloads, updates with approval | works, in daily use on one machine |
| Search indexes, librarian (web page, sources, Czech and English) | works; answer quality see `librarian.md` |
| Emergency quick cards (five, Czech and English) | works; text checked word for word against the sources with `tools/check-cards.py`; not reviewed by a medical professional |
| Start menu (find information, update, copy, set up an updating computer) | works; also the printable binder (`tools/make-binder.py`), the "what the library lacks" page and, on the updating computer, filling the drive by size with download retries |
| Copying from the live system's text mode (`sd-copy`) | works against the menu (`tests/m5/test_text_copy.sh`); in a booted image only once the next image is written |
| Linux launcher `start.sh` | works in a fresh Ubuntu VM with nothing installed (`tests/m5/vm_launcher.sh`), also from a drive mounted noexec |
| Live system (graphical kiosk and keyboard-only text mode) | image builds; boots in QEMU with UEFI Secure Boot and legacy BIOS; **never tested on real hardware** |
| Writing the live system to the drive (`setup/write-live.sh`, sudo) | works on a virtual USB disk: prepared by `prep-drive.sh`, written, boots to the menu with Secure Boot and BIOS, library partition unchanged (`tests/m4/test_write_live.sh`); not yet run on a real drive |
| Programs on the drive for Windows, macOS and Linux (`bin/<system>/`) | `tools/fetch-programs.py`, pinned in `config/programs.json`; the start files at the drive's top come from `tools/push-builder.sh` |
| Index settings and cards on the drive (`index/topics.json`, `index/cs-terms.json`, `quickcards/cards.json`) | `tools/drive-settings.py`; run by `push-builder.sh` and after every installed update |
| Windows and macOS launchers (`start.bat`, `start.command`) | built; **never tried on a real Windows PC or any Mac**. Windows parts tested under Wine, macOS not at all |
| Choice of the larger models (4B, 9B) | by free memory and CPU threads (Apple silicon: memory only), `drive/launch.py`; **not yet tried on a strong PC or a Mac**. MedGemma is not used; graphics cards only through Metal on Mac |
| Copying a drive (`bin/sd-clone`, menu button 3) | works on Linux; on Windows tested under Wine (`tests/m5/wine_copy.sh`); not built for macOS. The GPL programs' source code goes along (`bin/sources/`, `tools/fetch-programs.py --only sources`) |
| Setting up a new updating computer from the drive (`setup/updating-machine.sh`, menu button 4) | works in a fresh Ubuntu VM, also from a copy (`tests/m5/vm_e2e.sh`); asks for the password once through pkexec |
| Regular update checks | weekly (`sd-check.timer`, Sunday, skipped when the drive isn't plugged in); also the menu's "Check now". Never downloads without approval |
| Search inside PDF collections (zimgit books, manuals) | works for PDFs with text; scanned pages are not read |
| Setup on a machine other than the original | tested only in fresh VMs, not yet on a second real computer |

Whatever isn't working on a computer, anyone can still read the content: the data partition is exFAT, and the free Kiwix app opens
the `.zim` files on Windows, macOS, Linux and phones.
