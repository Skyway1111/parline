#!/usr/bin/env bash
# Start Parline and open it in the browser. Close the window or press Ctrl+C to stop it.
cd "$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)" || exit 1
PATH="$HOME/.local/bin:$PATH"
PORT="${PARLINE_PORT:-8765}"
URL="http://127.0.0.1:${PORT}"

up() { curl -fs -o /dev/null "$URL/api/meta"; }
open_url() {
  if command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$1" >/dev/null 2>&1
  elif command -v open >/dev/null 2>&1; then
    open "$1"
  fi
}

# Double-clicked from a Linux file manager: reopen in a terminal so the server has a window to live in.
if [ ! -t 1 ]; then
  for term in konsole kgx xterm; do
    command -v "$term" >/dev/null 2>&1 && exec "$term" -e "$PWD/start.sh"
  done
fi

if up; then
  echo "Parline is already running at $URL"
  open_url "$URL"
  exit
fi

for cmd in uv npm; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "Error: '$cmd' is required but not found in PATH." >&2
    exit 1
  fi
done

# Rebuild the UI when it is missing or older than its sources.
if [ ! -f web/dist/index.html ] || [ -n "$(find web/src web/index.html web/package.json -newer web/dist/index.html -print -quit)" ]; then
  (cd web && { [ -d node_modules ] || npm install; } && npm run build) || { read -rp "The UI build failed. Press Enter to close."; exit 1; }
fi

(for _ in $(seq 100); do up && { open_url "$URL"; exit; }; sleep 0.3; done) &
uv run parline
status=$?
[ $status -eq 0 ] || [ $status -eq 130 ] || read -rp "Parline stopped with an error. Press Enter to close."
