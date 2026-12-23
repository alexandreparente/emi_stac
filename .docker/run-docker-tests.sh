#!/usr/bin/env bash
# Runs the pytest suite.
#  - Inside the qgis/qgis Docker images (make test-docker-*), the repo is mounted at /src.
#  - Locally (make test), SRC_DIR points at the checkout and the system QGIS is used.
# The repo is linked as emi_stac/ so the plugin can be imported by its package name
# (the checkout folder name may differ, e.g. a flat layout cloned as another name).
set -euo pipefail

PLUGIN_NAME=emi_stac
SRC_DIR="${SRC_DIR:-/src}"
PLUGINS_DIR="${PLUGINS_DIR:-/tmp/qgis-test-plugins}"
mkdir -p "$PLUGINS_DIR"
ln -sfn "$SRC_DIR" "$PLUGINS_DIR/$PLUGIN_NAME"

QGIS_PYTHON=/usr/share/qgis/python
export PYTHONPATH="$PLUGINS_DIR:$QGIS_PYTHON${PYTHONPATH:+:$PYTHONPATH}"
export QT_QPA_PLATFORM=offscreen

python3 -m pytest --version >/dev/null 2>&1 \
  || python3 -m pip install --user --quiet --break-system-packages pytest

cd "$PLUGINS_DIR/$PLUGIN_NAME"
# -P: keep the plugin folder off sys.path so "import <plugin>" finds the package, not <plugin>.py
python3 -P -m pytest -p no:cacheprovider tests "$@"
