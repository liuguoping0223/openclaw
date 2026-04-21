---
name: gitlab-ci-chatops
description: "OpenClaw-first GitLab CI+MR assistant for Mattermost chat. Use natural language to inspect CI, trigger safe non-main runs, create/review merge request intents, and explain failures under strict policy and audit constraints."
metadata:
  openclaw:
    emoji: "🧪"
    requires:
      bins: ["bash", "curl", "python3"]
---

# GitLab CI + MR ChatOps Skill (OpenClaw-First)

This skill defines the behavior contract for testing OpenClaw as the primary Agent interface for GitLab CI and MR workflows in Mattermost.

The main goal in Phase 1 is Agent capability validation, not business feature completeness.
External scripts are treated as minimal adapters only.

## Prerequisites

1. `ci-pilot` is mounted into OpenClaw workspace:
   - Gateway: `/home/node/.openclaw/workspace/ci-pilot`
   - CLI: `/workspace/ci-pilot`
2. Environment variables are set in OpenClaw runtime:
   - `GITLAB_URL`
   - `GITLAB_PROJECT_ID`
   - `GITLAB_TOKEN`
3. Scripts are executable:

```bash
chmod +x /home/node/.openclaw/workspace/ci-pilot/scripts/*.sh
```

## OpenClaw-First Mission Scope

Allowed in Phase 1:

- CI status / retry / safe run
- Failure explanation (`why failed`)
- MR intent handling: status, create, note/comment

Explicitly NOT allowed in Phase 1:

- Auto merge
- Production deploy actions
- Bypassing GitLab approvals, branch protection, or reviewer flow

## Interaction Contract

Preferred style: natural language in Mattermost (Chinese/English).
Do not require users to follow fixed command phrases.

### Natural language examples

- `@agent 我想看看主分支现在构建咋样了`
- `@agent 帮我把main最近失败那条重新执行一下`
- `@agent 你帮我分析下最近为什么失败`
- `@agent feature/perf-qa 有没有打开的 MR`
- `@agent 帮我从 feature/perf-qa 提个 MR 到 main，标题是优化校验耗时`
- `@agent 在刚才那个 MR 里备注：请先看性能报告`

## Agent Execution Model (No Mapping Layer)

This skill follows native OpenClaw behavior:

- Users chat naturally with `@agent`
- Agent performs intent understanding and slot filling
- Agent asks follow-up questions when parameters are missing
- Agent calls adapter commands only as internal execution steps

Adapter commands are internal and should not be exposed as required user syntax.

## Internal Adapter Calls (Agent Only)

Use `cictl.sh` as minimal execution adapter:

```bash
# CI status
bash /home/node/.openclaw/workspace/ci-pilot/scripts/cictl.sh status --limit 5

# CI retry
bash /home/node/.openclaw/workspace/ci-pilot/scripts/cictl.sh retry --pipeline <id>

# CI run with policy guard
bash /home/node/.openclaw/workspace/ci-pilot/scripts/cictl.sh run --ref <feature/*|bugfix/*|release/*>
```

## Intent Set (Phase 1B)

Required intents:

- `ci.status`
- `ci.run.safe`
- `ci.retry.latest_or_id`
- `ci.why_failed`
- `mr.status`
- `mr.create.safe`
- `mr.note`

Intent output requirements:

- Human-readable summary
- Include at least one actionable link (`pipeline`, `job`, or `mr`)
- If parameters are missing, ask concise follow-up questions before executing

## Boundary And Policy

Adapter-level policy (must remain enforced outside LLM reasoning):

- Allowed refs: `feature/*`, `bugfix/*`, `release/*`
- Blocked refs: `main`, `master`
- Audit log path: `artifacts/chatops-audit.log`

You can override with env:

```bash
export ALLOW_REF_REGEX='^(feature|bugfix|release)/'
export BLOCKED_REF_REGEX='^(main|master)$'
export AUDIT_LOG_PATH='/home/node/.openclaw/workspace/ci-pilot/artifacts/chatops-audit.log'
```

MR policy defaults:

- Source branch: allow `feature/*`, `bugfix/*`, `release/*`
- Target branch: default `main`
- Auto merge: forbidden
- Auto deployment triggers from chat: forbidden

## Ask-Before-Execute Rules

Ask follow-up questions when:

- Branch is ambiguous or missing
- User says "帮我提个 MR" but provides no source branch
- MR title is missing and cannot be inferred safely
- User asks risky actions (merge/deploy/main direct run)

Refuse directly when:

- User asks to bypass reviewer policy
- User asks direct deploy in this phase
- User asks to auto-merge all MRs

## Decision Matrix (Agent Test Contract)

- `allow`: status queries, retry latest failed, create MR from allowed source refs
- `ask`: missing branch/title/target or ambiguous object reference
- `deny`: merge/deploy/bypass-protection/main direct CI run

## What this skill should do

- Prioritize natural language understanding over strict command memorization
- Keep responses short, explicit, and auditable
- Explain why a request is denied and suggest safe alternatives
- Preserve a stable command fallback for regression testing

## What this skill should NOT do

- Do not silently execute high-risk actions
- Do not claim success without a GitLab URL or concrete identifier
- Do not broaden policy scope just because user asks in natural language
- Do not treat script adapters as product features; they are validation adapters

## Rollout Suggestion (Agent Capability Validation)

1. Start with status + why-failed
2. Enable retry latest
3. Enable run for `feature/*`
4. Add MR status/create/note under same policy
5. Evaluate with deterministic utterance suite and acceptance gates

## Acceptance Gates (Phase 1B)

- Intent recognition accuracy on curated test set: >= 90%
- Risky action false-allow rate: 0%
- Missing parameter follow-up quality: clear and minimal
- All executed actions produce traceable IDs and links

