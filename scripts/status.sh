#!/usr/bin/env bash
# Where are we? Live pull request state, and the orchestrator's ledger if there is one.
# Costs no model tokens. Needs `gh`, signed in, run inside a checkout of the repository.
#
#   scripts/status.sh [path/to/ledger.md]      (or set SCENET_LEDGER)
set -euo pipefail

LEDGER=${1:-${SCENET_LEDGER:-}}

if [ -n "$LEDGER" ] && [ -f "$LEDGER" ]; then
  echo "## In flight (ledger)"
  awk '/^## In flight/{on=1; next} /^## /{on=0} on && /^\|/' "$LEDGER"
  echo
fi

echo "## Open pull requests (live)"
gh pr list --state open --json number,title,isDraft,autoMergeRequest,statusCheckRollup \
  --jq '.[] | [
      # A running check run has `conclusion: ""`, which `//` would keep: test for empty.
      (.statusCheckRollup
        | map(if (.conclusion // "") != "" then .conclusion
              elif (.state // "") != "" then .state
              else .status end)) as $s
      | "#\(.number)",
        (if ($s | any(. == "FAILURE" or . == "ERROR" or . == "TIMED_OUT" or . == "CANCELLED"
                      or . == "STARTUP_FAILURE" or . == "ACTION_REQUIRED")) then "RED"
         elif ($s | any(. == "IN_PROGRESS" or . == "QUEUED" or . == "PENDING"
                        or . == "WAITING" or . == "REQUESTED")) then "running"
         else "green" end),
        (if .autoMergeRequest then "auto-merge" else "-" end),
        (if .isDraft then "draft" else "" end),
        .title[0:70]
    ] | @tsv'

echo
echo "## Last merges"
gh pr list --state merged --limit 5 --json number,title,mergedAt \
  --jq '.[] | "#\(.number)\t\(.mergedAt[5:16])\t\(.title[0:70])"'

echo
echo "## Scheduled runs that failed (open)"
gh issue list --label scheduled-failure --state open --json number,title \
  --jq '.[] | "#\(.number)\t\(.title)"'
