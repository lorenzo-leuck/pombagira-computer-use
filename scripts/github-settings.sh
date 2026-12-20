#!/usr/bin/env bash
# Applies the repository's settings on GitHub. They are not files, so they live here and can be applied again.
# Needs the GitHub CLI logged in as an admin of the repository. Safe to run again: it updates what is there.
#   scripts/github-settings.sh            the settings below
#   scripts/github-settings.sh --strict   also no direct pushes to main for admins: every change through a pull request
#
# What it sets:
#   - "Report a vulnerability" on the Security tab (private reports, see SECURITY.md)
#   - main: changed only through pull requests whose CI passed and that a code owner approved (.github/CODEOWNERS),
#     never force-pushed or deleted. A review by Claude or anyone else never merges anything by itself.
#     Admins may still push directly, unless --strict; with --strict they merge their own pull requests past the
#     approval, since GitHub lets nobody approve their own.
#   - branches deleted after their pull request is merged
#   - labels for sorting issues
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

STRICT=0
[ "${1:-}" = --strict ] && STRICT=1
REPO="$(gh repo view --json nameWithOwner --jq .nameWithOwner)"
echo "== $REPO"

echo "== Private vulnerability reports"
gh api --silent -X PUT "repos/$REPO/private-vulnerability-reporting"

echo "== Pull requests: delete the branch after merging"
gh repo edit "$REPO" --delete-branch-on-merge >/dev/null

echo "== Rules for main"
# The checks are the CI's job names (.github/workflows/ci.yml). Rename a job there, rename it here.
if [ "$STRICT" = 1 ]; then
  BYPASS='[{"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "pull_request"}]'
else
  BYPASS='[{"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "always"}]'   # 5 is the admin role
fi
RULESET="$(cat <<JSON
{
  "name": "main",
  "target": "branch",
  "enforcement": "active",
  "bypass_actors": $BYPASS,
  "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
  "rules": [
    {"type": "deletion"},
    {"type": "non_fast_forward"},
    {"type": "pull_request", "parameters": {
      "required_approving_review_count": 1,
      "dismiss_stale_reviews_on_push": true,
      "require_code_owner_review": true,
      "require_last_push_approval": true,
      "required_review_thread_resolution": false}},
    {"type": "required_status_checks", "parameters": {
      "strict_required_status_checks_policy": false,
      "required_status_checks": [{"context": "Tests"}, {"context": "Scripts, extension and data"}]}}
  ]
}
JSON
)"
ID="$(gh api "repos/$REPO/rulesets" --jq '.[] | select(.name == "main") | .id')"
if [ -n "$ID" ]; then
  echo "$RULESET" | gh api --silent -X PUT "repos/$REPO/rulesets/$ID" --input -
else
  echo "$RULESET" | gh api --silent -X POST "repos/$REPO/rulesets" --input -
fi

echo "== Labels"
label() { gh label create "$1" --repo "$REPO" --color "$2" --description "$3" --force >/dev/null; }
label "good first issue" 7057ff "Small and well described: a good start"
label "help wanted"      008672 "The maintainer would welcome a pull request"
label "voice"            c5def5 "Misheard, or a sentence it does not understand"
label "multi-monitor"    c5def5 "Screens, layouts and placing windows"
label "gnome-extension"  c5def5 "The GNOME Shell extension"
label "no-nvidia"        c5def5 "Running without an NVIDIA card"
label "accessibility"    0e8a16 "For people who find a mouse or keyboard hard to use"
label "security"         b60205 "Safety rules; real vulnerabilities go to the Security tab instead"
label "claude-review"    d4c5f9 "A maintainer asks Claude to review this pull request"

echo "Done. See https://github.com/$REPO/settings/rules"
