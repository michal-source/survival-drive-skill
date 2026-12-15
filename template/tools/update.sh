#!/bin/bash
# Survival drive content updates. See: update.sh --help
exec "$(dirname "$(readlink -f "$0")")/../bin/sd-update" "$@"
