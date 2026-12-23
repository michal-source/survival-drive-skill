#!/bin/bash
# updating-machine.sh DATA_DIR [--take-over]
# Make this Ubuntu/Debian computer the one that keeps the survival drive up to date (spec §0.1b).
# Run from the drive menu ("Make this computer the updating machine") or by hand. Prints "STEP n/6 ..."
# lines for the menu. Asks for this computer's password once, in the system's own dialog (pkexec),
# to install system packages. Only one computer updates a drive: if another one is written on the drive,
# this stops unless --take-over is given (the menu asks first).
set -uo pipefail
SRC=$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)
DATA=$(readlink -f "${1:?usage: updating-machine.sh DATA_DIR [--take-over]}"); TAKE=${2:-}
R=$HOME/survival-drive
fail() { echo "FAIL $*"; exit 1; }

echo "STEP 1/6 Kontrola počítače / Checking this computer"
grep -q "boot=casper" /proc/cmdline && fail "Běží živý systém z disku, který po restartu vše zapomene. Nejdřív nainstalujte Ubuntu. / This is the live system, which forgets everything on restart: install Ubuntu first."
command -v apt-get >/dev/null || fail "Je potřeba Ubuntu nebo Debian. / Needs Ubuntu or Debian."
[ "$(uname -m)" = x86_64 ] || fail "Je potřeba 64bitový počítač (x86_64). / Needs a 64-bit PC (x86_64)."
free_gb=$(df -BG --output=avail "$HOME" | tail -1 | tr -dc 0-9)
[ "${free_gb:-0}" -ge 10 ] || fail "Na tomto počítači je volných jen ${free_gb} GB, potřeba je 10 GB. / Only ${free_gb} GB free here, 10 GB needed."
python3 -c "import urllib.request; urllib.request.urlopen('https://download.kiwix.org/', timeout=20)" 2>/dev/null || fail "Počítač není připojený k internetu. / No internet connection."
[ -f "$DATA/.survival-drive.json" ] || fail "Disk není připojený ($DATA). / The drive is not connected."
python3 - "$DATA" "$TAKE" <<'P' || exit 1
import json, os, sys
m = json.load(open(os.path.join(sys.argv[1], ".survival-drive.json"))); u = m.get("updater") or {}
me = open("/etc/machine-id").read().strip()[:12]
if u and u.get("id") != me and sys.argv[2] != "--take-over":
    print(f"FAIL Disk už aktualizuje počítač {u.get('host')} (od {u.get('since', '?')[:10]}). / "
          f"The drive is already updated by {u.get('host')}."); sys.exit(1)
P
echo "   ok: $(. /etc/os-release; echo "$PRETTY_NAME"), ${free_gb} GB volno / free, internet ok"

echo "STEP 2/6 Kopíruji nástroje do $R / Copying the tools to $R"
if [ "$SRC" != "$R" ]; then
  T=$SRC; [ -d "$DATA/builder/template/bin" ] && T=$DATA/builder/template    # the drive's own copy of the tools
  mkdir -p "$R"
  tar -C "$T" --exclude=./.git --exclude=./vendor/pyenv --exclude=__pycache__ -cf - . | tar -C "$R" -xf - || fail "kopírování selhalo / copy failed"
  echo "   ok: z / from $T"
else
  echo "   ok: nástroje už tu jsou / tools already here"
fi

echo "STEP 3/6 Systémové balíčky: zadejte heslo k tomuto počítači / System packages: enter this computer's password"
if command -v pkexec >/dev/null; then
  pkexec bash "$R/setup/m0-root-setup.sh" --updater || fail "Instalace balíčků nedoběhla (zrušeno nebo chybné heslo). Ručně: sudo bash $R/setup/m0-root-setup.sh --updater / Package install did not finish."
else
  fail "Chybí pkexec. Spusťte v terminálu: sudo bash $R/setup/m0-root-setup.sh --updater a pak tento krok znovu. / Run that in a terminal, then retry."
fi

echo "STEP 4/6 Připravuji programy / Getting the programs ready"
# The drive carries the same pinned builds (bin/linux-x86_64, models/multilingual-e5-small): take them from
# there; m0-user-setup then downloads only what is missing (Python packages, or all of it from an old drive).
B=$DATA/bin/linux-x86_64; . "$R/config/sd.conf"
for p in llama kiwix; do
  if [ -d "$B/$p" ] && [ ! -e "$R/vendor/$p" ]; then
    mkdir -p "$R/vendor" && cp -R "$B/$p" "$R/vendor/" && chmod -R u+x "$R/vendor/$p" && echo "   $p: z disku / from the drive"
  fi
done
E=$(ls "$DATA"/models/multilingual-e5-small*.gguf 2>/dev/null | head -1)
if [ -n "$E" ] && [ ! -s "$TEST_DIR/models/e5.gguf" ]; then
  mkdir -p "$TEST_DIR/models" && cp "$E" "$TEST_DIR/models/e5.part" &&
    echo "$EMB_SHA256  $TEST_DIR/models/e5.part" | sha256sum -c --quiet && mv "$TEST_DIR/models/e5.part" "$TEST_DIR/models/e5.gguf" &&
    echo "   e5: z disku / from the drive"
fi
bash "$R/setup/m0-user-setup.sh" || fail "Stažení programů selhalo, zkuste to znovu. / Download failed, try again."

echo "STEP 5/6 Zapisuji na disk, že ho aktualizuje tento počítač / Writing this computer onto the drive as its updater"
python3 - "$DATA" <<'P' || fail "zápis na disk selhal / could not write to the drive"
import datetime, json, os, sys
p = os.path.join(sys.argv[1], ".survival-drive.json"); m = json.load(open(p))
m["updater"] = {"id": open("/etc/machine-id").read().strip()[:12], "host": os.uname().nodename,
                "since": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}
json.dump(m, open(p + ".tmp", "w"), indent=1, ensure_ascii=False); os.replace(p + ".tmp", p)
P
if [ "$DATA" != /mnt/SURVIVAL_DATA ]; then      # a copied drive keeps the folder the desktop opens it at
  mkdir -p ~/.config/survival-drive; touch ~/.config/survival-drive/local.conf
  sed -i '/^DATA_DIR=/d' ~/.config/survival-drive/local.conf; echo "DATA_DIR=$DATA" >> ~/.config/survival-drive/local.conf
fi

echo "STEP 6/6 První kontrola aktualizací / First check for updates"
"$R/tools/update.sh" --data "$DATA" --check | tail -3 || echo "   kontrola se nepovedla, zkusí ji znovu sám / the check will run again by itself"
echo "DONE Hotovo. Od teď tento počítač disk aktualizuje, vždy až po vašem schválení; nechte disk připojený. / Done. From now on this computer updates the drive, always after your approval; leave the drive plugged in."
