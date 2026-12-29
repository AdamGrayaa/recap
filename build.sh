#!/usr/bin/env bash
# Puts the app and its libraries in one folder, the way Azure Functions wants them.
#   bash build.sh /tmp/package
set -euo pipefail
target=${1:?folder to build into}
cd "$(dirname "$0")"
mkdir -p "$target"
cp -R function_app.py host.json recap web samples "$target"
find "$target" -name __pycache__ -prune -exec rm -r {} +
python3 -m pip install --quiet --only-binary :all: --python-version 3.13 --platform manylinux2014_x86_64 --platform manylinux_2_28_x86_64 --platform manylinux_2_34_x86_64 \
  --target "$target/.python_packages/lib/site-packages" --requirement requirements.txt
