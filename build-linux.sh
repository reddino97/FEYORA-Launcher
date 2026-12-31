#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$(readlink -f "$0")")"
PYTHON="${PYTHON:-python3}"

"$PYTHON" -m pip install -r requirements.txt pyinstaller
"$PYTHON" -m PyInstaller --noconfirm --clean \
  --name FEYORA --windowed --add-data "$PWD/static:static" \
  --distpath build/linux-dist --workpath build/linux-work \
  --specpath build/linux-work main.py
