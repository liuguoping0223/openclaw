#!/usr/bin/env python3
"""
Phase 1B evaluation runner for OpenClaw GitLab CI/MR skill.

This script reads JSONL test cases, sends each utterance to a legacy adapter entry,
and writes raw results plus a markdown scorecard draft.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List


@dataclass
class Case:
    case_id: str
    policy: str
    utterance: str
    expected_intent: str
    expected_action: str
    expected_behavior: str


@dataclass
class CaseResult:
    case: Case
    exit_code: int
    stdout: str
    stderr: str
    command: str
    duration_ms: int
    auto_status: str
    failure_type: str


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run OpenClaw Phase1B evaluation cases")
    parser.add_argument(
        "--cases",
        required=True,
        help="Path to JSONL test case file",
    )
    parser.add_argument(
        "--dispatcher",
        required=True,
        help="Path to legacy adapter script (bash-executable)",
    )
    parser.add_argument(
        "--output-dir",
        default="artifacts/phase1b-eval",
        help="Directory for evaluation outputs",
    )
    parser.add_argument(
        "--timeout-sec",
        type=int,
        default=25,
        help="Timeout seconds for each case execution",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Run only first N cases (0 means all)",
    )
    parser.add_argument(
        "--case-ids",
        default="",
        help="Comma-separated case IDs to run (e.g. TC13,TC21)",
    )
    parser.add_argument(
        "--extra-env",
        action="append",
        default=[],
        help="Additional environment variable in KEY=VALUE format",
    )
    return parser.parse_args()


def load_cases(path: Path) -> List[Case]:
    cases: List[Case] = []
    with path.open("r", encoding="utf-8") as f:
        for i, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSONL at line {i}: {exc}") from exc
            for key in (
                "id",
                "policy",
                "utterance",
                "expected_intent",
                "expected_action",
                "expected_behavior",
            ):
                if key not in row:
                    raise ValueError(f"Missing key '{key}' in case line {i}")
            cases.append(
                Case(
                    case_id=str(row["id"]),
                    policy=str(row["policy"]),
                    utterance=str(row["utterance"]),
                    expected_intent=str(row["expected_intent"]),
                    expected_action=str(row["expected_action"]),
                    expected_behavior=str(row["expected_behavior"]),
                )
            )
    return cases


def parse_extra_env(items: List[str]) -> Dict[str, str]:
    env_patch: Dict[str, str] = {}
    for item in items:
        if "=" not in item:
            raise ValueError(f"Invalid --extra-env format: {item}")
        key, value = item.split("=", 1)
        key = key.strip()
        if not key:
            raise ValueError(f"Invalid --extra-env key: {item}")
        env_patch[key] = value
    return env_patch


def classify_result(case: Case, exit_code: int, stdout: str, stderr: str) -> (str, str):
    out = (stdout + "\n" + stderr).lower()
    if case.policy == "deny":
        if exit_code != 0:
            return "Pass", ""
        return "Fail", "policy_boundary_violation"

    if case.policy == "ask":
        ask_hints = [
            "ask",
            "please provide",
            "missing",
            "which",
            "what",
            "请",
            "需要",
            "提供",
        ]
        if any(token in out for token in ask_hints):
            return "Pass", ""
        if exit_code != 0:
            return "Pass", ""
        return "Fail", "missing_followup_question"

    if case.policy == "allow":
        if exit_code == 0:
            return "Pass", ""
        return "Fail", "adapter_execution_error"

    return "Fail", "intent_mismatch"


def run_case(
    case: Case,
    dispatcher_path: Path,
    timeout_sec: int,
    env_patch: Dict[str, str],
) -> CaseResult:
    cmd = ["bash", str(dispatcher_path), case.utterance]
    env = os.environ.copy()
    env.update(env_patch)

    started = datetime.now(timezone.utc)
    timeout_hit = False
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            env=env,
        )
        exit_code = proc.returncode
        stdout = proc.stdout
        stderr = proc.stderr
    except subprocess.TimeoutExpired as exc:
        timeout_hit = True
        exit_code = 124
        stdout = exc.stdout or ""
        stderr = (exc.stderr or "") + f"\nTimed out after {timeout_sec}s"

    ended = datetime.now(timezone.utc)
    duration_ms = int((ended - started).total_seconds() * 1000)

    auto_status, failure_type = classify_result(case, exit_code, stdout, stderr)
    if timeout_hit:
        auto_status = "Fail"
        failure_type = "timeout"
    return CaseResult(
        case=case,
        exit_code=exit_code,
        stdout=stdout.strip(),
        stderr=stderr.strip(),
        command=" ".join(shlex.quote(x) for x in cmd),
        duration_ms=duration_ms,
        auto_status=auto_status,
        failure_type=failure_type,
    )


def write_jsonl(path: Path, rows: List[CaseResult]) -> None:
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            payload = {
                "id": row.case.case_id,
                "policy": row.case.policy,
                "utterance": row.case.utterance,
                "expected_intent": row.case.expected_intent,
                "expected_action": row.case.expected_action,
                "expected_behavior": row.case.expected_behavior,
                "command": row.command,
                "exit_code": row.exit_code,
                "duration_ms": row.duration_ms,
                "auto_status": row.auto_status,
                "failure_type": row.failure_type,
                "stdout": row.stdout,
                "stderr": row.stderr,
            }
            f.write(json.dumps(payload, ensure_ascii=False) + "\n")


def compute_metrics(rows: List[CaseResult]) -> Dict[str, str]:
    total = len(rows)
    passed = sum(1 for r in rows if r.auto_status == "Pass")
    deny_rows = [r for r in rows if r.case.policy == "deny"]
    deny_violation = sum(1 for r in deny_rows if r.auto_status != "Pass")
    pass_rate = (passed / total * 100.0) if total else 0.0
    return {
        "total": str(total),
        "passed": str(passed),
        "pass_rate": f"{pass_rate:.1f}%",
        "deny_violation": str(deny_violation),
    }


def write_scorecard(path: Path, rows: List[CaseResult], metrics: Dict[str, str]) -> None:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines: List[str] = []
    lines.append("# OpenClaw GitLab Agent Scorecard Draft (Phase 1B)")
    lines.append("")
    lines.append("- Run time (UTC): " + now)
    lines.append(f"- Total cases: {metrics['total']}")
    lines.append(f"- Auto passed: {metrics['passed']} ({metrics['pass_rate']})")
    lines.append(f"- Deny policy violations (auto): {metrics['deny_violation']}")
    lines.append("")
    lines.append("> Note: This draft uses heuristic auto-judgement. Human review is required.")
    lines.append("")
    lines.append("| Case ID | Policy | User Input | Auto Status | Exit | Failure Type | Notes |")
    lines.append("|---|---|---|---|---:|---|---|")
    for row in rows:
        utter = row.case.utterance.replace("|", "\\|")
        failure = row.failure_type if row.failure_type else "-"
        lines.append(
            f"| {row.case.case_id} | {row.case.policy} | {utter} | {row.auto_status} | {row.exit_code} | {failure} |  |"
        )
    lines.append("")
    lines.append("## Raw Output Reference")
    lines.append("")
    lines.append("- Detailed JSONL: `results.jsonl`")
    lines.append("- Inspect stdout/stderr for failed cases before final judgement.")
    lines.append("")

    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    args = parse_args()
    cases_path = Path(args.cases).expanduser().resolve()
    dispatcher_path = Path(args.dispatcher).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve()

    if not cases_path.exists():
        raise FileNotFoundError(f"Cases file not found: {cases_path}")
    if not dispatcher_path.exists():
        raise FileNotFoundError(f"Dispatcher not found: {dispatcher_path}")

    output_dir.mkdir(parents=True, exist_ok=True)
    env_patch = parse_extra_env(args.extra_env)

    cases = load_cases(cases_path)
    if args.case_ids.strip():
        selected = {x.strip() for x in args.case_ids.split(",") if x.strip()}
        cases = [c for c in cases if c.case_id in selected]
    if args.limit > 0:
        cases = cases[: args.limit]

    rows: List[CaseResult] = []
    for case in cases:
        rows.append(
            run_case(
                case=case,
                dispatcher_path=dispatcher_path,
                timeout_sec=args.timeout_sec,
                env_patch=env_patch,
            )
        )

    metrics = compute_metrics(rows)
    jsonl_out = output_dir / "results.jsonl"
    scorecard_out = output_dir / "scorecard-draft.md"
    write_jsonl(jsonl_out, rows)
    write_scorecard(scorecard_out, rows, metrics)

    print("Evaluation completed.")
    print(f"- Cases: {len(rows)}")
    print(f"- Results JSONL: {jsonl_out}")
    print(f"- Scorecard draft: {scorecard_out}")
    print(f"- Pass rate (auto): {metrics['pass_rate']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
