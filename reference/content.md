# Content

Profiles in `config/profiles/`, each including the one before:

| Profile | For |
|---|---|
| `lite` | basics, disks from 256 GB |
| `core-1tb` | pictures, practical Q&A, energy, food, radio, larger models |
| `hdd-1tb` | plus books and education |
| `full-2tb` | everything in the catalogue |

```bash
~/survival-drive/tools/update.sh --plan lite
~/survival-drive/tools/update.sh --fill lite
sd status
```
Sizes change with every Kiwix release: always quote `--plan`, never this file. To change the selection, copy a profile
to a new name; `"exclude"` drops items. The catalogue is `config/items.json`. It leans towards English and Czech;
for another language add the matching Kiwix items to the catalogue, the profile and `config/topics.json`.

**Updates:** `--check` reports, `--approve IDS` downloads. Nothing is replaced without approval, and an old version is
removed only after the new one passed its checksum.

**A 100 GB file at 20 Mbit/s takes about 11 hours.**

## Licences
The repo contains no content, only download addresses. Each catalogue item has `licence` and `shareable`. Items with
`"shareable": false` (for example MedGemma and the video channels) must be left out of copies given to others.
