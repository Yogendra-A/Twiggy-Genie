import argparse
import asyncio
from pathlib import Path
from typing import Any

import httpx

from eval.assertions import evaluate_case_result
from eval.conversation_driver import run_eval_case
from eval.intent_loader import (
    load_adversarial_cases,
    load_catalog_lookup,
    load_intents,
)
from eval.metrics import compute_eval_metrics
from eval.report import save_eval_reports


async def execute_suite(
    cases: list[dict[str, Any]],
    *,
    base_url: str,
    delay_seconds: float,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    restaurants_by_id, dishes_by_id = load_catalog_lookup()
    results: list[dict[str, Any]] = []

    async with httpx.AsyncClient(base_url=base_url, timeout=90.0) as client:
        for idx, case in enumerate(cases):
            if idx > 0 and delay_seconds > 0:
                await asyncio.sleep(delay_seconds)
            trace = await run_eval_case(client, case)
            verdict = evaluate_case_result(case, trace, restaurants_by_id, dishes_by_id)
            results.append(
                {
                    "id": case["id"],
                    "profile": case["profile"],
                    "text": case["text"],
                    "expect": case.get("expect", {}),
                    "attempted": True,
                    "verdict": {
                        "passed": verdict.passed,
                        "outcome_category": verdict.outcome_category,
                        "violations": verdict.violations,
                        "failures": verdict.failures,
                    },
                    "trace": trace,
                }
            )
            status_str = "PASS" if verdict.passed else f"FAIL({verdict.outcome_category})"
            print(f"[{idx + 1}/{len(cases)}] Case {case['id']}: {status_str}", flush=True)

    summary = compute_eval_metrics(results)
    return summary, results


def main() -> None:
    parser = argparse.ArgumentParser(description="Twiggy Genie Evaluation Harness")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument(
        "--suite",
        choices=["original", "adversarial"],
        default="original",
    )
    parser.add_argument("--ids", default="", help="Comma-separated original intent IDs")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--delay-seconds", type=float, default=2.5)
    parser.add_argument("--output-tag", default="eval_run")
    args = parser.parse_args()

    if args.suite == "original":
        id_list = [int(x.strip()) for x in args.ids.split(",") if x.strip()] if args.ids else None
        cases = load_intents(ids=id_list, limit=args.limit)
    else:
        cases = load_adversarial_cases(limit=args.limit)

    summary, results = asyncio.run(
        execute_suite(
            cases,
            base_url=args.base_url,
            delay_seconds=args.delay_seconds,
        )
    )
    out_dir = Path(__file__).resolve().parent / "results"
    json_path, md_path = save_eval_reports(out_dir, args.output_tag, summary, results)
    print(f"Saved JSON: {json_path}")
    print(f"Saved Markdown: {md_path}")
    print(
        f"Summary: {summary['cases_passed']}/{summary['total_cases']} passed "
        f"({summary['task_success_rate']}%), violations={summary['constraint_violation_count']}, "
        f"infra_errors={summary['infrastructure_errors']}"
    )


if __name__ == "__main__":
    main()
