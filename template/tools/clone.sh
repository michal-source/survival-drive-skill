#!/bin/bash
# clone.sh TARGET_FOLDER [--shareable] [--profile P] [--dry-run] [--builder-from GIT_URL]
# Copy this drive onto the mounted data partition of another drive. Details: bin/sd-clone --help
exec "$(dirname "$(readlink -f "$0")")/../bin/sd-clone" "$@"
