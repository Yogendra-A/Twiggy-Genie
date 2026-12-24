import json
from pathlib import Path
from typing import Any


def save_eval_reports(
    output_dir: Path,
    tag: str,
    summary: dict[str, Any],
    case_results: list[dict[str, Any]],
) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / f"{tag}.json"
    md_path = output_dir / f"{tag}.md"

    payload = {"summary": summary, "cases": case_results}
    with json_path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)

    lines = [
        f"# Twiggy Genie Evaluation Report ({tag})",
        "",
        "## Summary Metrics",
        "",
        f"- **Total Cases:** {summary['total_cases']}",
        f"- **Attempted:** {summary['cases_attempted']}",
        f"- **Passed:** {summary['cases_passed']}",
        f"- **Failed:** {summary['cases_failed']}",
        f"- **Infrastructure Errors:** {summary['infrastructure_errors']}",
        f"- **Task Success Rate:** {summary['task_success_rate']}%",
        f"- **Constraint Violations:** {summary['constraint_violation_count']} ({summary['constraint_violation_rate']}% of cases)",
        f"- **Violations by Category:** `{summary['violations_by_category']}`",
        f"- **Avg MCP Tool Calls / Case:** {summary['avg_mcp_tool_calls']}",
        f"- **All-Case Latency (ms):** avg `{summary['avg_latency_ms']}`, median `{summary['median_latency_ms']}`, p95 `{summary['p95_latency_ms']}`",
        f"- **Successful-Case Latency (ms):** avg `{summary.get('successful_avg_latency_ms', 0.0)}`, median `{summary.get('successful_median_latency_ms', 0.0)}`, p95 `{summary.get('successful_p95_latency_ms', 0.0)}`",
        f"- **Infra-Error Latency (ms):** avg `{summary.get('infra_error_avg_latency_ms', 0.0)}`",
        f"- **Total LLM Calls:** {summary['total_llm_calls']}",
        f"- **Provider Usage (turns):** `{summary['provider_usage']}`",
        f"- **Model Usage (turns):** `{summary['model_usage']}`",
        f"- **Fallback Rate:** {summary['fallback_rate']}% ({summary['fallback_turns']}/{summary['total_turns']} turns)",
        f"- **Tokens:** input `{summary['input_tokens']}`, output `{summary['output_tokens']}` (missing turns: {summary['missing_token_turns']})",
        f"- **Estimated Cost (USD):** `{summary['estimated_cost_usd']}` (status: `{summary['cost_status']}`)",
        "",
        "## Case Results",
        "",
        "| ID | City | Diet | Outcome | Passed | Notes |",
        "|---:|------|------|---------|--------|-------|",
    ]
    for c in case_results:
        cid = c["id"]
        prof = c.get("profile", {})
        v = c["verdict"]
        notes = "; ".join(v.get("failures", []) + [x["detail"] for x in v.get("violations", [])])
        notes_clean = notes.replace("|", "/")[:140]
        lines.append(
            f"| {cid} | {prof.get('city', '')} | {prof.get('diet', '')} | {v['outcome_category']} | {v['passed']} | {notes_clean} |"
        )

    with md_path.open("w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    return json_path, md_path
