#!/bin/sh
# Survival Drive: start on Linux. Double-click (choose "Run") or in a terminal: sh start.sh
# The live OS runs it as: start.sh --live. Everything runs from the drive (bin/linux-<arch>/); nothing is installed.
# If the drive is mounted so programs can't run from it (noexec), they are copied to a temp folder first.
D=$(cd "$(dirname "$0")" && pwd)
A=$(uname -m); [ "$A" = aarch64 ] && A=arm64
B=$D/bin/linux-$A
L=$D/builder/template/drive/launch.py
[ -f "$L" ] || { echo "Na disku chybí builder/template (nástroje). / The drive's tools are missing."; exit 1; }
if [ ! -d "$B" ]; then
  echo "Pro tento počítač (linux-$A) nejsou na disku programy. / No programs for this computer on the drive."
  command -v python3 >/dev/null && exec python3 "$L" "$@"; exit 1
fi
if ! "$B/python/bin/python3" -c "" 2>/dev/null; then
  # Only what the launcher runs (Python, kiwix-serve, llama-server + its libraries: ~1/3 of bin/), to a temp
  # folder on disk (/var/tmp: /run/user is small, in memory). Kept for the next start if it is the same version.
  T=${TMPDIR:-/var/tmp}/survival-drive-bin-$(id -u)
  if ! cmp -s "$B/PROGRAMS.json" "$T/PROGRAMS.json" || ! "$T/python/bin/python3" -c "" 2>/dev/null; then
    echo "Disk nedovoluje spouštět programy, kopíruji je do $T… / The drive does not allow running programs; copying them to $T…"
    rm -rf "${T:?}"; mkdir -p "$T/llama" &&
    cp -R "$B/python" "$B/kiwix" "$T/" &&
    cp "$B/llama/llama-server" "$B/llama/"*.so* "$T/llama/" &&
    chmod -R u+x "$T" && cp "$B/PROGRAMS.json" "$T/" ||
      { echo "Kopírování se nepovedlo (málo místa v $T?). / Copying failed (not enough space in $T?)"; exit 1; }
  fi
  B=$T
fi
export PYTHONPYCACHEPREFIX=${XDG_RUNTIME_DIR:-/tmp}/survival-drive-pycache   # Python's cache goes to temp, never onto the drive
SD_BIN=$B PYTHONIOENCODING=utf-8 exec "$B/python/bin/python3" "$L" "$@"
