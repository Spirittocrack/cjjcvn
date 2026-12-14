#!/bin/bash
# Double-click to open the India Trader Dashboard.
cd "$(dirname "$0")" || exit 1
PY=""
for c in python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then echo "Python 3.9+ is needed."; open "https://www.python.org/downloads/"; read -r -p "Press Return to close."; exit 1; fi
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
echo "Starting India Trader Dashboard..."
"$PY" -I app/server.py
echo "Stopped. Your data is in the \"trader\" folder."
