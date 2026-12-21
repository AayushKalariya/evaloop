import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATASET = ROOT / "evals" / "datasets" / "acme-vacation-v1.json"
RUNS_DIRECTORY = ROOT / "evals" / "runs"


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float | None:
    # Standard, uncached Messages API rates in USD per million tokens.
    # https://platform.claude.com/docs/en/about-claude/pricing
    if model != "claude-haiku-5-5":
        return None
    input_rate, output_rate = (0.50, 2.50) if input_tokens > 100_000 else (0.10, 0.50)
    return round((input_tokens * input_rate + output_tokens * output_rate) / 1_000_000, 9)


def run_case(endpoint: str, document: str, case: dict) -> dict:
    request = Request(
        endpoint,
        data=json.dumps({"document": document, "question": case["question"]}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    result = {
        "case_id": case["id"],
        "category": case["category"],
        "question": case["question"],
    }
    started = perf_counter()
    try:
        with urlopen(request, timeout=40) as response:
            payload = json.load(response)
        answer = payload["answer"]
        model = payload["model"]
        usage = payload["usage"]
        result.update(
            status="answered",
            answer=answer,
            model=model,
            usage=usage,
            estimated_cost_usd=estimate_cost(model, usage["input_tokens"], usage["output_tokens"]),
        )
    except HTTPError as error:
        with error:
            result.update(status="error", error=f"Q&A API returned HTTP {error.code}.")
    except (URLError, TimeoutError):
        result.update(status="error", error="Could not reach the Q&A API or the request timed out.")
    except (ValueError, KeyError, TypeError):
        result.update(status="error", error="The Q&A API returned an unexpected response.")

    result["latency_ms"] = round((perf_counter() - started) * 1_000, 1)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Run an EvalLoop dataset through the Q&A API.")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()

    try:
        dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
        dataset_id = dataset["id"]
        document_path = dataset["document"]
        document = (ROOT / document_path).read_text(encoding="utf-8")
        cases = dataset["cases"]
        if not cases or not document.strip():
            raise ValueError("The dataset needs at least one case and a nonempty document.")
        case_ids = [case["id"] for case in cases]
        if len(case_ids) != len(set(case_ids)):
            raise ValueError("Case IDs must be unique.")
        if any(not case["question"].strip() or not case["category"].strip() for case in cases):
            raise ValueError("Every case needs a question and category.")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        parser.error(f"Cannot load dataset: {error}")

    started_at = datetime.now(timezone.utc)
    run_id = started_at.strftime("%Y%m%dT%H%M%S%fZ")
    endpoint = f"{args.base_url.rstrip('/')}/api/ask"
    RUNS_DIRECTORY.mkdir(parents=True, exist_ok=True)
    output = RUNS_DIRECTORY / f"{run_id}.json"
    results = []
    for case in cases:
        result = run_case(endpoint, document, case)
        results.append(result)
        print(f'{case["id"]}: {result["status"]} ({result["latency_ms"]:.1f} ms)', flush=True)

    answered = sum(result["status"] == "answered" for result in results)
    costs = [result.get("estimated_cost_usd") for result in results]
    estimated_total = round(sum(costs), 9) if all(cost is not None for cost in costs) else None
    run = {
        "run_id": run_id,
        "started_at": started_at.isoformat(),
        "dataset_id": dataset_id,
        "document": document_path,
        "endpoint": endpoint,
        "answered": answered,
        "errors": len(cases) - answered,
        "estimated_total_cost_usd": estimated_total,
        "results": results,
    }
    with output.open("x", encoding="utf-8") as handle:
        json.dump(run, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    print(f"Recorded {answered}/{len(cases)} answers in {output.relative_to(ROOT)}.")
    return 0 if answered == len(cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
