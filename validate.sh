#!/usr/bin/env bash
# Pre-submission validation script for expense-audit-env
# Usage: bash validate.sh <HF_SPACE_URL> [REPO_DIR]
# Example: bash validate.sh https://your-username-expense-audit-env.hf.space .

set -euo pipefail

GREEN="\033[0;32m"
RED="\033[0;31m"
BOLD="\033[1m"
NC="\033[0m"

PING_URL="${1:-http://localhost:7860}"
REPO_DIR="${2:-.}"
DOCKER_BUILD_TIMEOUT=300

pass() { printf "${GREEN}${BOLD}PASS${NC} %s\n" "$1"; }
fail() { printf "${RED}${BOLD}FAIL${NC} %s\n" "$1"; }
log()  { printf "${BOLD}%s${NC}\n" "$1"; }

run_with_timeout() {
  local timeout=$1; shift
  if command -v timeout &>/dev/null; then
    timeout "$timeout" "$@"
  else
    "$@"
  fi
}

printf "\n"
printf "${BOLD}==========================================${NC}\n"
printf "${BOLD}  Expense Audit Env - Pre-Submit Checks  ${NC}\n"
printf "${BOLD}==========================================${NC}\n\n"

log "Step 1/3: Pinging HF Space /reset ..."

HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" \
  -X POST "$PING_URL/reset" \
  -H "Content-Type: application/json" \
  -d '{}' \
  --max-time 30 2>/dev/null || echo "000")

if [ "$HTTP_CODE" = "200" ]; then
  pass "/reset returned HTTP 200"
elif [ "$HTTP_CODE" = "000" ]; then
  fail "HF Space not reachable (connection failed or timed out)"
  echo "  Hint: Check the Space URL and make sure it is running."
  echo "  Try: curl -s -o /dev/null -w '%{http_code}' -X POST $PING_URL/reset"
  exit 1
else
  fail "/reset returned HTTP $HTTP_CODE (expected 200)"
  echo "  Hint: Make sure the Space is running and the URL is correct."
  exit 1
fi

log "Step 2/3: Running docker build ..."

if ! command -v docker &>/dev/null; then
  fail "docker command not found"
  echo "  Hint: Install Docker from https://docs.docker.com/get-docker/"
  exit 1
fi

if [ -f "$REPO_DIR/Dockerfile" ]; then
  DOCKER_CONTEXT="$REPO_DIR"
elif [ -f "$REPO_DIR/server/Dockerfile" ]; then
  DOCKER_CONTEXT="$REPO_DIR/server"
else
  fail "No Dockerfile found in repo root or server/ directory"
  exit 1
fi

echo "  Found Dockerfile in $DOCKER_CONTEXT"

BUILD_OK=false
BUILD_OUTPUT=$(run_with_timeout "$DOCKER_BUILD_TIMEOUT" \
  docker build "$DOCKER_CONTEXT" 2>&1) && BUILD_OK=true

if [ "$BUILD_OK" = true ]; then
  pass "Docker build succeeded"
else
  fail "Docker build failed (timeout=${DOCKER_BUILD_TIMEOUT}s)"
  printf "%s\n" "$BUILD_OUTPUT" | tail -20
  exit 1
fi

log "Step 3/3: Running openenv validate ..."

if ! command -v openenv &>/dev/null; then
  fail "openenv command not found"
  echo "  Hint: pip install openenv-core"
  exit 1
fi

VALIDATE_OK=false
VALIDATE_OUTPUT=$(cd "$REPO_DIR" && openenv validate 2>&1) && VALIDATE_OK=true

if [ "$VALIDATE_OK" = true ]; then
  pass "openenv validate passed"
  [ -n "$VALIDATE_OUTPUT" ] && echo "  $VALIDATE_OUTPUT"
else
  fail "openenv validate failed"
  printf "%s\n" "$VALIDATE_OUTPUT"
  exit 1
fi

printf "\n"
printf "${BOLD}==========================================${NC}\n"
printf "${GREEN}${BOLD}  All 3/3 checks passed!${NC}\n"
printf "${GREEN}${BOLD}  Your submission is ready to submit.${NC}\n"
printf "${BOLD}==========================================${NC}\n\n"

exit 0
