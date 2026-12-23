#!/bin/bash
# Survival Drive — M0 user-level setup on the build machine (no sudo). Idempotent.
set -euo pipefail
R=~/survival-drive
. $R/config/sd.conf
S=~/.local/state/survival-drive
mkdir -p $S/aria2 $S/log $S/queue ~/.config/systemd/user $TEST_DIR/downloads $R/vendor

# aria2 RPC secret (local only, never printed)
[ -s $S/aria2/rpc-secret ] || (umask 077; head -c 24 /dev/urandom | base64 | tr -d '/+=' > $S/aria2/rpc-secret)

# Pinned binaries
if [ ! -x $R/vendor/llama/llama-server ]; then
  echo "Fetching llama.cpp $LLAMA_TAG (ubuntu-x64, CPU)"
  t=$(mktemp -d); curl -fsSL -o $t/l.tgz "https://github.com/ggml-org/llama.cpp/releases/download/$LLAMA_TAG/llama-$LLAMA_TAG-bin-ubuntu-x64.tar.gz"
  mkdir -p $R/vendor/llama && tar -xzf $t/l.tgz -C $R/vendor/llama --strip-components=1 && rm -rf $t
fi
if [ ! -x $R/vendor/kiwix/kiwix-serve ]; then
  echo "Fetching kiwix-tools (official static build)"
  t=$(mktemp -d); curl -fsSL -o $t/k.tgz "$KIWIX_TOOLS_URL"
  mkdir -p $R/vendor/kiwix && tar -xzf $t/k.tgz -C $R/vendor/kiwix --strip-components=1 && rm -rf $t
fi

if [ ! -x $R/vendor/pyenv/bin/python ]; then
  echo "Python packages for the index builds and the librarian"
  python3 -m venv $R/vendor/pyenv && $R/vendor/pyenv/bin/python -m pip install -q "numpy==$NUMPY_VERSION" "libzim==$LIBZIM_VERSION"
fi
if [ ! -s $TEST_DIR/models/e5.gguf ]; then
  echo "Embedding model (130 MB)"
  mkdir -p $TEST_DIR/models; curl -fsSL -o $TEST_DIR/models/e5.part "$EMB_URL"
  echo "$EMB_SHA256  $TEST_DIR/models/e5.part" | sha256sum -c --quiet && mv $TEST_DIR/models/e5.part $TEST_DIR/models/e5.gguf
fi

chmod +x $R/bin/* $R/tools/*.sh
cp $R/systemd/*.service $R/systemd/*.timer ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now sd-aria2.service sd-worker.service sd-worker-cpu.service sd-ratecap.timer sd-summary.timer sd-check.timer
sleep 4
systemctl --user --no-pager --plain list-units 'sd-*'
$R/bin/sd-ratecap --show | sed 's/^/aria2 limit now: /'
