#!/usr/bin/env bash
# UKWR status save (28 Nov 2026). Used by the GitHub Actions checks.
# Clones the small "status" branch, writes this run's row and reports into it (tools/ukwr-status-write.py),
# and force-pushes ONE commit with no history, so the branch stays small. Never touches main.
# If another job pushed in between, it starts again from the new status branch (3 tries).
# Usage: ukwr-status-save.sh JOB OUT_DIR EXIT_CODE DUE_DAYS SCRIPT_FINGERPRINT
# Needs GITHUB_TOKEN, GITHUB_REPOSITORY, GITHUB_SERVER_URL, GITHUB_RUN_ID in the environment.
set -u
JOB=$1; OUT=$2; RC=$3; DUE=$4; FPR=$5
HERE=$(cd "$(dirname "$0")" && pwd)
REMOTE="https://x-access-token:${GITHUB_TOKEN}@github.com/${GITHUB_REPOSITORY}.git"
RUN_URL="${GITHUB_SERVER_URL}/${GITHUB_REPOSITORY}/actions/runs/${GITHUB_RUN_ID}"
WRITE_RC=1
for TRY in 1 2 3; do
  rm -rf /tmp/status-wt
  if git clone -q --depth 1 --branch status --single-branch "$REMOTE" /tmp/status-wt 2>/dev/null; then
    OLD=$(git -C /tmp/status-wt rev-parse HEAD)
  else
    mkdir -p /tmp/status-wt && git -C /tmp/status-wt init -q && git -C /tmp/status-wt remote add origin "$REMOTE"
    OLD=""
  fi
  python3 "$HERE/ukwr-status-write.py" "$JOB" "$OUT" /tmp/status-wt "$RC" "$RUN_URL" "$DUE" "$FPR"
  WRITE_RC=$?
  cd /tmp/status-wt
  git config user.name "github-actions[bot]"
  git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
  git add -A
  TREE=$(git write-tree)
  COMMIT=$(git commit-tree "$TREE" -m "status: $JOB $(date -u +%FT%TZ)")
  if git push -q --force-with-lease="refs/heads/status:${OLD}" origin "$COMMIT:refs/heads/status"; then
    cd - >/dev/null; echo "status saved (try $TRY)"
    python3 "$HERE/ukwr-notify.py" "$JOB" "/tmp/status-wt/status/$JOB.json"
    exit $WRITE_RC
  fi
  cd - >/dev/null; echo "status push refused (try $TRY), starting again"; sleep $((TRY*10))
done
echo "STOP: could not save the status branch after 3 tries"; exit 1
