#!/usr/bin/env bash
# Runs inside qgis/qgis images. The repo is mounted at /src (flat layout).
set -euo pipefail

PLUGIN_NAME=emi_stac
PLUGINS_DIR=/tmp/plugins
mkdir -p "$PLUGINS_DIR"
ln -sfn /src "$PLUGINS_DIR/$PLUGIN_NAME"

export PYTHONPATH="$PLUGINS_DIR${PYTHONPATH:+:$PYTHONPATH}"
export QT_QPA_PLATFORM=offscreen

python3 -m pytest --version >/dev/null 2>&1 \
  || python3 -m pip install --user --quiet --break-system-packages pytest

cd "$PLUGINS_DIR/$PLUGIN_NAME"
python3 -m pytest -p no:cacheprovider tests "$@"
