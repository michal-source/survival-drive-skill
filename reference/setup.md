# Setup

**Build machine:** Ubuntu 26.04, 4 cores, 8 GB RAM, about 60 GB free on its own disk. It should stay on for days.
Other distributions: untested.

## 1. Tools
```bash
sudo bash ~/survival-drive/setup/m0-root-setup.sh
```
Installs packages, lets the user's services run without a login, adds mount points. It ends by restarting the
user's services, which can close running programs of that user.
```bash
bash ~/survival-drive/setup/m0-user-setup.sh
```
Downloads pinned llama.cpp, Kiwix tools, Python packages and the 130 MB embedding model, then starts the services.
Add `~/survival-drive/bin` to PATH for the `sd` command.

## 2. Disk
Any USB disk from 256 GB. An SSD is much faster to search; a hard disk works.

**Both commands erase the disk.** The script refuses if the serial number differs, or if the disk is not USB or is mounted.
- New, healthy disk: `sudo bash ~/survival-drive/setup/prep-drive.sh /dev/sdX SERIAL`
- Old disk: `sudo bash ~/survival-drive/setup/surface-test.sh /dev/sdX SERIAL` tests every sector first (about 5 h per TB).

Layout: small boot partitions, 20 GB for the live system, the rest exFAT, mounted at `/mnt/SURVIVAL_DATA`.

## 3. Mark the drive
```bash
~/survival-drive/tools/update.sh init --label SURVIVAL --reserve-gb 50
```
Downloads refuse to write to an unmarked or missing drive and pause when the reserve would be used up.

## Speed cap
`config/sd.conf` caps downloads at 20 Mbit/s. Override in `~/.config/survival-drive/local.conf`:
`DAY_LIMIT=2441K`, `NIGHT_LIMIT=0` (0 = no cap), `NIGHT_START`, `NIGHT_END`.
