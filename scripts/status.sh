#!/usr/bin/env bash
# Where are we? Live pull request state, and the orchestrator's ledger if there is one.
# Costs no model tokens. Needs `gh`, signed in; runs from any directory.
#
#   scripts/status.sh [path/to/ledger.md]      (or set SCENET_LEDGER)
set -euo pipefail

LEDGER=${1:-${SCENET_LEDGER:-}}

if [ -n "$LEDGER" ] && [ -f "$LEDGER" ]; then
  echo "## In flight (ledger)"
  awk '/^## In flight/{on=1; next} /^## /{on=0} on && /^\|/' "$LEDGER"
  echo
fi

cd "$(dirname "$0")/.."   # gh finds the repository from the working directory

echo "## Open pull requests (live)"
gh pr list --state open --json number,title,isDraft,autoMergeRequest,mergeStateStatus,statusCheckRollup \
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
        (if .mergeStateStatus == "DIRTY" then "CONFLICT" else "" end),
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

echo
echo "## Push run on main (shown when red)"
# What the merge queue leaves out runs only there, and no pull request shows it. The run that
# ended last speaks for main; a cancelled one says nothing either way.
gh run list --workflow ci.yml --branch main --event push --status completed --limit 20 \
  --json conclusion,headSha,updatedAt,url \
  --jq '[.[] | select(.conclusion != "cancelled")] | sort_by(.updatedAt) | last
        | select(. != null and .conclusion != "success")
        | "RED\t\(.headSha[0:8])\t\(.conclusion)\t\(.url)"'

echo
echo "## Merge queue"
# A queued pull request has no auto-merge request any more: only this shows one was dropped.
# Numbers only, so that the waiter fires on entering and leaving, not on each entry's state.
gh api graphql -F owner='{owner}' -F name='{repo}' -f query='
  query($owner: String!, $name: String!) {
    repository(owner: $owner, name: $name) {
      mergeQueue(branch: "main") { entries(first: 30) { nodes { pullRequest { number } } } }
    }
  }' --jq '[(.data.repository.mergeQueue.entries.nodes // [])[] | "#\(.pullRequest.number)"]
          | if length == 0 then "none" else join(" ") end'
