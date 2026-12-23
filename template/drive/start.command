#!/bin/sh
# Survival Drive: start on a Mac. Double-click this file in Finder; a Terminal window opens. Keep it open.
# Everything runs from the drive (bin/macos-<arch>/); nothing is installed.
D=$(cd "$(dirname "$0")" && pwd)
A=$(uname -m); [ "$A" = arm64 ] || A=x86_64
B=$D/bin/macos-$A
L=$D/builder/template/drive/launch.py
if [ ! -d "$B" ]; then echo "Pro tento Mac (macos-$A) nejsou na disku programy. / No programs for this Mac on the drive."; read -r _; exit 1; fi
if ! "$B/python/bin/python3" -c "" 2>/dev/null; then
  # Only what the launcher runs (Python, kiwix-serve, llama-server + its libraries: ~1/3 of bin/), to a temp
  # folder on disk ($TMPDIR: the Mac's own temp folder). Kept for the next start if it is the same version.
  T=${TMPDIR:-/tmp}/survival-drive-bin-$(id -u)
  if ! cmp -s "$B/PROGRAMS.json" "$T/PROGRAMS.json" || ! "$T/python/bin/python3" -c "" 2>/dev/null; then
    echo "Disk nedovoluje spouštět programy, kopíruji je do $T… / The drive does not allow running programs; copying them to $T…"
    rm -rf "${T:?}"; mkdir -p "$T/llama" &&
    cp -R "$B/python" "$B/kiwix" "$T/" &&
    cp "$B/llama/llama-server" "$B/llama/"*.dylib "$T/llama/" &&
    chmod -R u+x "$T" && { xattr -dr com.apple.quarantine "$T" 2>/dev/null; true; } && cp "$B/PROGRAMS.json" "$T/" ||
      { echo "Kopírování se nepovedlo (málo místa v $T?). / Copying failed (not enough space in $T?)"; exit 1; }
  fi
  B=$T
fi
export PYTHONPYCACHEPREFIX=${TMPDIR:-/tmp}/survival-drive-pycache   # Python's cache goes to temp, never onto the drive
SD_BIN=$B PYTHONIOENCODING=utf-8 "$B/python/bin/python3" "$L" "$@"
echo; echo "Survival Drive skončil. Okno můžete zavřít. / Survival Drive stopped. You can close this window."
