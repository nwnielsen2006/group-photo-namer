#!/bin/bash
# Opens Group Photo Namer on Linux. The first time, it also gets the add-ons.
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
for p in python3.13 python3.14 python3.12 python3; do
  p="$(command -v "$p")"
  if [ -n "$p" ] && "$p" -c 'import sys, tkinter; sys.exit(not (3, 12) <= sys.version_info[:2] <= (3, 14))' >/dev/null 2>&1 \
     && "$p" -m pip --version >/dev/null 2>&1; then python="$p"; break; fi
done
if [ -z "$python" ]; then
  echo
  echo "  Group Photo Namer needs Python 3.13 (3.12 and 3.14 should also work),"
  echo "  with its window and add-on tools. To get them, copy the line for your"
  echo "  system into a terminal, then open Group Photo Namer again:"
  echo
  echo "  Ubuntu, Mint, Debian:  sudo apt install python3 python3-tk python3-pip"
  echo "  Fedora:                sudo dnf install python3 python3-tkinter python3-pip"
  echo "  Arch:                  sudo pacman -S python tk python-pip"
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
    echo "  The add-ons do not work on this computer. It may be too old, or missing a system part."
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
