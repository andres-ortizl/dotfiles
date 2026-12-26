#!/usr/bin/env bash
# SubagentStop for coder, reviewer, explorer and designer: send a report back once when it lacks the lines its agent file names.
set -euo pipefail

input=$(cat)
[ "$(jq -r '.stop_hook_active // false' <<<"$input")" = true ] && exit 0
# An agent with an assignment of a loop hands its report to `atelier submit`, which checks it.
transcript=$(jq -r '.agent_transcript_path // ""' <<<"$input")
[ -f "$transcript" ] && grep -qE 'Assignment: [^ ]+, (coder|reviewer), round [0-9]+, loop /' "$transcript" && exit 0

report=$(jq -r '.last_assistant_message // ""' <<<"$input")
ending=$(tail -c 1500 <<<"$report")

missing=()
for line in "Not checked:" "Notices:"; do
  grep -qF "$line" <<<"$ending" || missing+=("$line")
done
if [ "$(jq -r '.agent_type // ""' <<<"$input")" = coder ]; then
  grep -qF "Red run:" <<<"$report" || missing+=("Red run:")
fi
[ ${#missing[@]} -eq 0 ] && exit 0

jq -n --arg m "$(printf '`%s` ' "${missing[@]}")" \
  '{decision: "block", reason: ("Finish your report with the lines your agent file names. Missing: " + $m)}'
