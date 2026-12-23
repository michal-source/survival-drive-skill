#!/usr/bin/env python3
"""drive-settings.py [--data DIR] [--config DIR]   Put the librarian's settings onto the drive.

config/topics.json -> index/topics.json (only the items the drive holds), config/cs-terms.json ->
index/cs-terms.json, config/quickcards.json -> quickcards/cards.json. Rewrites only what changed.
Also run by tools/push-builder.sh and after every installed update (sd-update).
"""
import argparse, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin"))
from sdlib import conf, drive_settings, marker  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--data", default=conf().get("DATA_DIR", "/mnt/SURVIVAL_DATA"))
ap.add_argument("--config")
a = ap.parse_args()
if not marker(a.data):
    sys.exit(f"no survival drive at {a.data}")
w = drive_settings(a.data, a.config)
print("written: " + ", ".join(w) if w else "settings on the drive are up to date")
