#!/usr/bin/env bash
# Start Parline and open it in the browser. Close the window or press Ctrl+C to stop it.
cd "$(dirname "$(readlink -f "$0")")" || exit 1
PATH="$HOME/.local/bin:$PATH"
URL=http://127.0.0.1:8765
up() { curl -fs -o /dev/null "$URL"; }

# Double-clicked from a file manager: reopen in a terminal so the server has a window to live in.
if [ ! -t 1 ]; then
  for term in konsole kgx xterm; do
    command -v "$term" >/dev/null && exec "$term" -e "$PWD/start.sh"
  done
fi

if up; then
  echo "Parline is already running."
  xdg-open "$URL"
  exit
fi

# Rebuild the UI when it is missing or older than its sources.
if [ ! -f web/dist/index.html ] || [ -n "$(find web/src web/index.html web/package.json -newer web/dist/index.html -print -quit)" ]; then
  (cd web && { [ -d node_modules ] || npm install; } && npm run build) || { read -rp "The UI build failed. Press Enter to close."; exit 1; }
fi

(for _ in $(seq 100); do up && exec xdg-open "$URL"; sleep 0.3; done) &
uv run parline
status=$?
[ $status -eq 0 ] || [ $status -eq 130 ] || read -rp "Parline stopped with an error. Press Enter to close."
