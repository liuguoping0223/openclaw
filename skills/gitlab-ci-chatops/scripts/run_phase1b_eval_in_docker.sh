#!/usr/bin/env bash
set -euo pipefail

# Run Phase 1B eval runner inside Docker, avoiding host Python dependency.
#
# Usage:
#   bash scripts/run_phase1b_eval_in_docker.sh
#   bash scripts/run_phase1b_eval_in_docker.sh --limit 10
#   bash scripts/run_phase1b_eval_in_docker.sh --output-dir /disk2/liugp/work_Agent/docs/plans/phase1/artifacts/phase1b-eval
#
# Optional env:
#   OPENCLAW_IMAGE         Docker image to run (default: openclaw:local)
#   CASES_FILE             JSONL cases file
#   DISPATCHER_PATH        legacy adapter path (required for adapter-baseline mode)
#   OUTPUT_DIR             output directory on host
#   TIMEOUT_SEC            per-case timeout
#   ENV_FILE               docker --env-file path (default: /disk2/liugp/work_Agent/OpenClaw-test/.env)
#   WORK_AGENT_DIR         host path of work_Agent repo
#   CI_PILOT_DIR           host path of ci-pilot repo

OPENCLAW_IMAGE="${OPENCLAW_IMAGE:-openclaw:local}"
WORK_AGENT_DIR="${WORK_AGENT_DIR:-/disk2/liugp/work_Agent}"
CI_PILOT_DIR="${CI_PILOT_DIR:-/disk2/liugp/work_CI/test/ci-pilot}"
CASES_FILE="${CASES_FILE:-/workspace/work_Agent/docs/plans/phase1/openclaw-gitlab-agent-eval-cases-phase1b.jsonl}"
DISPATCHER_PATH="${DISPATCHER_PATH:-}"
OUTPUT_DIR="${OUTPUT_DIR:-/workspace/work_Agent/docs/plans/phase1/artifacts/phase1b-eval}"
TIMEOUT_SEC="${TIMEOUT_SEC:-25}"
ENV_FILE="${ENV_FILE:-/disk2/liugp/work_Agent/OpenClaw-test/.env}"
DOCKER_USER="${DOCKER_USER:-$(id -u):$(id -g)}"

EXTRA_ARGS=("$@")

if [[ ! -d "$WORK_AGENT_DIR" ]]; then
  echo "WORK_AGENT_DIR not found: $WORK_AGENT_DIR" >&2
  exit 2
fi
if [[ ! -d "$CI_PILOT_DIR" ]]; then
  echo "CI_PILOT_DIR not found: $CI_PILOT_DIR" >&2
  exit 2
fi
if [[ ! -f "$ENV_FILE" ]]; then
  echo "ENV_FILE not found: $ENV_FILE" >&2
  exit 2
fi
if [[ -z "$DISPATCHER_PATH" ]]; then
  echo "DISPATCHER_PATH is required for adapter-baseline evaluation." >&2
  echo "Example: DISPATCHER_PATH=/workspace/ci-pilot/scripts/chatops_dispatch.sh" >&2
  exit 2
fi

docker run --rm \
  --user "$DOCKER_USER" \
  --env-file "$ENV_FILE" \
  -v "$WORK_AGENT_DIR:/workspace/work_Agent" \
  -v "$CI_PILOT_DIR:/workspace/ci-pilot" \
  "$OPENCLAW_IMAGE" \
  python3 /workspace/work_Agent/OpenClaw-test/skills/gitlab-ci-chatops/scripts/run_phase1b_eval.py \
    --cases "$CASES_FILE" \
    --dispatcher "$DISPATCHER_PATH" \
    --output-dir "$OUTPUT_DIR" \
    --timeout-sec "$TIMEOUT_SEC" \
    "${EXTRA_ARGS[@]}"
