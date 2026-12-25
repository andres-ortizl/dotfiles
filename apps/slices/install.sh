#!/usr/bin/env bash
# Puts `slices` and `slices-hook` in ~/.local/bin. They run the code of this checkout, so a pull updates them.
set -euo pipefail

if ! command -v uv >/dev/null; then
  echo "slices: uv is not installed, so slices is not either"
  exit 0
fi
# The old script was a link to a file that is gone.
[ ! -L "$HOME/.local/bin/slices" ] || [ -e "$HOME/.local/bin/slices" ] || rm "$HOME/.local/bin/slices"
uv tool install --quiet --force --editable "$(cd "$(dirname "$0")" && pwd)"
