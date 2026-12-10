#!/bin/sh
# Double-click this on macOS (it opens Terminal), or run it on Linux.
# It starts the project-local launcher; the first run installs AllSpeak.
cd "$(dirname "$0")" || exit 1
if command -v python3 >/dev/null 2>&1; then
    exec python3 start.py "$@"
fi
if command -v python >/dev/null 2>&1; then
    exec python start.py "$@"
fi
echo "Python 3 is required. Install it from https://www.python.org/downloads/ and run this again."
printf "Press Return to close."
read _
