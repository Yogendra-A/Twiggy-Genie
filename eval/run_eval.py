import argparse
import asyncio
import json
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


def _load_existing_results(partial_path: Path, json_path: Path) -> dict[Any, dict[str, Any]]:
    by_id: dict[Any, dict[str, Any]] = {}
    if json_path.exists():
        with json_path.open("r", encoding="utf-8") as f:
            data = json.load(f)
            for item in data.get("cases", []):
                by_id[item["id"]] = item
    if partial_path.exists():
        with partial_path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                item = json.loads(line)
                by_id[item["id"]] = item
    return by_id


async def execute_suite(
    cases: list[dict[str, Any]],
    *,
    base_url: str,
    delay_seconds: float,
    partial_path: Path,
    existing_by_id: dict[Any, dict[str, Any]] | None = None,
    retry_infra: bool = False,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    restaurants_by_id, dishes_by_id = load_catalog_lookup()
    prior = existing_by_id or {}
    results: list[dict[str, Any]] = []
    partial_path.parent.mkdir(parents=True, exist_ok=True)

    async with httpx.AsyncClient(base_url=base_url, timeout=90.0) as client:
        for idx, case in enumerate(cases):
            cid = case["id"]
            prev = prior.get(cid)
            if prev is not None and (
                not retry_infra
                or prev.get("verdict", {}).get("outcome_category") != "infra_error"
            ):
                results.append(prev)
                print(
                    f"[{idx + 1}/{len(cases)}] Case {cid}: RESUMED ({prev['verdict']['outcome_category']})",
                    flush=True,
                )
                continue

            if idx > 0 and delay_seconds > 0:
                await asyncio.sleep(delay_seconds)

            trace = await run_eval_case(client, case)
            verdict = evaluate_case_result(case, trace, restaurants_by_id, dishes_by_id)
            record = {
                "id": cid,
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
            results.append(record)
            with partial_path.open("a", encoding="utf-8") as pf:
                pf.write(json.dumps(record, ensure_ascii=False) + "\n")

            status_str = "PASS" if verdict.passed else f"FAIL({verdict.outcome_category})"
            print(f"[{idx + 1}/{len(cases)}] Case {cid}: {status_str}", flush=True)

            if trace.get("quota_exhausted"):
                print(
                    "STOPPING EARLY: Daily provider quota exhausted. "
                    "Re-run with --resume --retry-infra once capacity resets.",
                    flush=True,
                )
                break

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
    parser.add_argument("--delay-seconds", type=float, default=1.5)
    parser.add_argument("--output-tag", default="eval_run")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--retry-infra", action="store_true")
    args = parser.parse_args()

    if args.suite == "original":
        id_list = [int(x.strip()) for x in args.ids.split(",") if x.strip()] if args.ids else None
        cases = load_intents(ids=id_list, limit=args.limit)
    else:
        cases = load_adversarial_cases(limit=args.limit)

    out_dir = Path(__file__).resolve().parent / "results"
    partial_path = out_dir / f"{args.output_tag}.partial.jsonl"
    json_path = out_dir / f"{args.output_tag}.json"

    existing_by_id: dict[Any, dict[str, Any]] = {}
    if args.resume:
        existing_by_id = _load_existing_results(partial_path, json_path)
    elif partial_path.exists():
        partial_path.unlink()

    summary, results = asyncio.run(
        execute_suite(
            cases,
            base_url=args.base_url,
            delay_seconds=args.delay_seconds,
            partial_path=partial_path,
            existing_by_id=existing_by_id,
            retry_infra=args.retry_infra,
        )
    )
    saved_json, saved_md = save_eval_reports(out_dir, args.output_tag, summary, results)
    print(f"Saved JSON: {saved_json}")
    print(f"Saved Markdown: {saved_md}")
    print(
        f"Summary: {summary['cases_passed']}/{summary['total_cases']} passed "
        f"({summary['task_success_rate']}%), violations={summary['constraint_violation_count']}, "
        f"infra_errors={summary['infrastructure_errors']}"
    )


if __name__ == "__main__":
    main()
