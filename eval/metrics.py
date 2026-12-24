from collections import Counter
import math
from typing import Any


def _percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = (len(sorted_vals) - 1) * p
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (idx - lo)


def compute_eval_metrics(case_results: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(case_results)
    attempted = sum(1 for c in case_results if c.get("attempted", True))
    passed = sum(1 for c in case_results if c["verdict"]["passed"])
    infra_errors = sum(
        1 for c in case_results if c["verdict"]["outcome_category"] == "infra_error"
    )
    failed = total - passed

    violation_counts: Counter[str] = Counter()
    cases_with_violations = 0
    for c in case_results:
        vlist = c["verdict"].get("violations", [])
        if vlist:
            cases_with_violations += 1
        for v in vlist:
            violation_counts[v["category"]] += 1

    total_violations = sum(violation_counts.values())
    tool_calls_per_case: list[int] = []
    latencies_ms: list[float] = []
    success_latencies_ms: list[float] = []
    infra_latencies_ms: list[float] = []
    total_llm_calls = 0
    provider_counts: Counter[str] = Counter()
    model_counts: Counter[str] = Counter()
    fallback_turns = 0
    total_turns = 0
    input_tokens = 0
    output_tokens = 0
    missing_token_turns = 0
    total_cost_usd = 0.0
    missing_cost_turns = 0

    for c in case_results:
        turns = c.get("trace", {}).get("turns", [])
        case_tools = 0
        case_latency = 0.0
        for t in turns:
            total_turns += 1
            tm = t.get("turn_metrics") or {}
            case_tools += int(tm.get("mcp_tool_calls") or len(t.get("tool_calls", [])))
            case_latency += float(tm.get("wall_clock_latency_ms") or 0.0)
            total_llm_calls += int(tm.get("llm_calls") or 0)
            prov = tm.get("provider") or "unknown"
            mod = tm.get("model") or "unknown"
            provider_counts[prov] += 1
            model_counts[mod] += 1
            if tm.get("fallback_used"):
                fallback_turns += 1
            in_t = tm.get("input_tokens")
            out_t = tm.get("output_tokens")
            if isinstance(in_t, int) and isinstance(out_t, int):
                input_tokens += in_t
                output_tokens += out_t
            else:
                missing_token_turns += 1
            cost = tm.get("estimated_cost_usd")
            if isinstance(cost, (int, float)):
                total_cost_usd += float(cost)
            else:
                missing_cost_turns += 1

        if turns:
            tool_calls_per_case.append(case_tools)
            latencies_ms.append(case_latency)
            if c["verdict"]["outcome_category"] == "infra_error":
                infra_latencies_ms.append(case_latency)
            else:
                success_latencies_ms.append(case_latency)

    sorted_lat = sorted(latencies_ms)
    sorted_ok_lat = sorted(success_latencies_ms)
    avg_latency = round(sum(latencies_ms) / len(latencies_ms), 2) if latencies_ms else 0.0
    med_latency = round(_percentile(sorted_lat, 0.50), 2)
    p95_latency = round(_percentile(sorted_lat, 0.95), 2)
    ok_avg_latency = (
        round(sum(success_latencies_ms) / len(success_latencies_ms), 2)
        if success_latencies_ms
        else 0.0
    )
    ok_med_latency = round(_percentile(sorted_ok_lat, 0.50), 2)
    ok_p95_latency = round(_percentile(sorted_ok_lat, 0.95), 2)
    infra_avg_latency = (
        round(sum(infra_latencies_ms) / len(infra_latencies_ms), 2)
        if infra_latencies_ms
        else 0.0
    )

    if total_turns == 0:
        cost_status = "unavailable"
    elif missing_cost_turns == 0:
        cost_status = "estimated"
    elif missing_cost_turns < total_turns:
        cost_status = "partial"
    else:
        cost_status = "unavailable"

    return {
        "total_cases": total,
        "cases_attempted": attempted,
        "cases_passed": passed,
        "cases_failed": failed,
        "infrastructure_errors": infra_errors,
        "task_success_rate": round((passed / total) * 100, 2) if total else 0.0,
        "constraint_violation_count": total_violations,
        "cases_with_violations": cases_with_violations,
        "constraint_violation_rate": round((cases_with_violations / total) * 100, 2)
        if total
        else 0.0,
        "violations_by_category": dict(violation_counts),
        "avg_mcp_tool_calls": round(
            sum(tool_calls_per_case) / len(tool_calls_per_case), 2
        )
        if tool_calls_per_case
        else 0.0,
        "avg_latency_ms": avg_latency,
        "median_latency_ms": med_latency,
        "p95_latency_ms": p95_latency,
        "successful_avg_latency_ms": ok_avg_latency,
        "successful_median_latency_ms": ok_med_latency,
        "successful_p95_latency_ms": ok_p95_latency,
        "infra_error_avg_latency_ms": infra_avg_latency,
        "total_turns": total_turns,
        "total_llm_calls": total_llm_calls,
        "provider_usage": dict(provider_counts),
        "model_usage": dict(model_counts),
        "fallback_turns": fallback_turns,
        "fallback_rate": round((fallback_turns / total_turns) * 100, 2)
        if total_turns
        else 0.0,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "missing_token_turns": missing_token_turns,
        "estimated_cost_usd": round(total_cost_usd, 6)
        if cost_status != "unavailable"
        else None,
        "cost_status": cost_status,
    }
