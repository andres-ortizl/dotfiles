#!/usr/bin/env bash
# Puts `atelier` in ~/.local/bin and writes the roles of config/agents in every harness that is here.
set -euo pipefail

if ! command -v uv >/dev/null; then
  echo "atelier: uv is not installed, so atelier is not either"
  exit 0
fi
here="$(cd "$(dirname "$0")" && pwd)"
uv tool install --quiet --force --editable "$here"
"$(uv tool dir --bin)/atelier" install "$here/../../config/agents"
