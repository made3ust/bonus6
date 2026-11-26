#!/usr/bin/env bash
# usage: shot.sh <out.png> <url> [width] [height] [wait_ms]
out="$(cygpath -w "$PWD/$1")"; url="$2"; w="${3:-1600}"; h="${4:-900}"; t="${5:-8000}"
prof="$(cygpath -w "$TEMP/shot-profile")"
"/c/Program Files/Google/Chrome/Application/chrome.exe" --headless=new --disable-gpu --hide-scrollbars \
  --user-data-dir="$prof" --window-size="$w,$h" --virtual-time-budget="$t" \
  --screenshot="$out" "$url" >/dev/null 2>&1
ls -la "$1" | awk '{print $5, $NF}'
