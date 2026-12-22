#!/bin/bash
# Opens Group Photo Namer on a Mac. The first time, it also gets the add-ons.
cd "$(dirname "$0")" || exit 1
here="$(pwd)"
files="$here/app files"

finish() { echo; read -r -p "  Press Enter to close. " _; exit "$1"; }

echo
echo "  Group Photo Namer"
if [ ! -f "$files/App/app.py" ]; then
  echo "  Keep this file in its folder, next to \"app files\". Unzip the download first."
  finish 1
fi

python=""
for p in /Library/Frameworks/Python.framework/Versions/3.13/bin/python3.13 \
         /opt/homebrew/bin/python3.13 /usr/local/bin/python3.13 "$(command -v python3.13)"; do
  if [ -x "$p" ] && "$p" -c 'import tkinter' >/dev/null 2>&1; then python="$p"; break; fi
done
if [ -z "$python" ]; then
  echo
  echo "  Group Photo Namer needs Python 3.13, which is free."
  echo
  echo "  1. Go to  https://www.python.org/downloads/release/python-31317/"
  echo "  2. Download and run \"macOS 64-bit universal2 installer\"."
  echo "  3. Then open Group Photo Namer again."
  finish 1
fi

have_addons() {
  "$1" -s -c 'import sys; sys.path.insert(0, sys.argv[1]); import cv2, numpy, PIL.Image, PIL.ImageTk, pypdfium2' "$files/Packages" >/dev/null 2>&1
}

if ! have_addons "$python"; then
  echo
  echo "  First time setup: getting the add-ons the app needs."
  echo "  This takes a few minutes and only happens once."
  echo
  rm -rf "$files/Packages.new"
  if ! "$python" -s -m pip install --disable-pip-version-check --only-binary=:all: \
       --target "$files/Packages.new" -r "$files/requirements.txt"; then
    rm -rf "$files/Packages.new"
    echo
    echo "  The add-ons could not be installed. Check the internet and try again."
    finish 1
  fi
  rm -rf "$files/Packages"
  mv "$files/Packages.new" "$files/Packages"
  if ! have_addons "$python"; then
    echo
    echo "  The add-ons do not work on this computer. They need macOS 14 or newer."
    finish 1
  fi
fi

log="$files/last-start.txt"
nohup "$python" -E -s "$files/App/app.py" >"$log" 2>&1 &
app=$!
sleep 4
if ! kill -0 "$app" 2>/dev/null && [ -s "$log" ]; then
  echo
  echo "  The app could not open. This is what went wrong:"
  echo
  tail -n 15 "$log"
  finish 1
fi
echo "  The app is open. You can close this window."
exit 0
