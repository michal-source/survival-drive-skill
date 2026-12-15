#!/bin/bash
# verify.sh [--data DIR] [--quick]   Report only; never changes anything.
exec "$(dirname "$(readlink -f "$0")")/../bin/sd-verify" "$@"
