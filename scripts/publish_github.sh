#!/usr/bin/env bash
# Publish the local repository to GitHub.
# Usage: scripts/publish_github.sh [git@github.com:USER/REPO.git]
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if [ $# -lt 1 ]; then
  cat <<'EOF'
No remote given. Do this once:

  1. Create an empty repository at https://github.com/new
     (name: koka-tv, no README, no .gitignore, no license).
  2. Copy its SSH or HTTPS URL and run:

       scripts/publish_github.sh git@github.com:<user>/koka-tv.git

  SSH check:  ssh -T git@github.com
  HTTPS alternative:
       scripts/publish_github.sh https://github.com/<user>/koka-tv.git

  If the machine has no GitHub credentials, move the repository as a bundle:

       scripts/make_bundle.sh
       # copy the .bundle file, then on another machine:
       git clone koka-tv.bundle koka-tv
EOF
  exit 0
fi

REMOTE="$1"
git remote remove origin 2>/dev/null || true
git remote add origin "$REMOTE"
git branch -M main
git push -u origin main
echo "pushed: $REMOTE"
