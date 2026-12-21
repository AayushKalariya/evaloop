import argparse
import json
import os
from pathlib import Path

from dotenv import load_dotenv
from langfuse import Langfuse

from evals.run import DEFAULT_DATASET, ROOT


def export_run(client: Langfuse, run: dict, dataset: dict) -> list[tuple[str, str]]:
    if run["dataset_id"] != dataset["id"] or run["document"] != dataset["document"]:
        raise ValueError("The run and dataset do not match.")
    cases = {case["id"]: case for case in dataset["cases"]}
    answers = [result for result in run["results"] if result["status"] == "answered"]
    if not answers:
        raise ValueError("The run contains no answers.")
    if any(cases[result["case_id"]]["question"] != result["question"] for result in answers):
        raise ValueError("A saved question differs from the dataset. Use the original dataset version.")

    traces = []
    for result in answers:
        case = cases[result["case_id"]]
        trace_id = client.create_trace_id(seed=f'evaloop:{run["run_id"]}:{case["id"]}')
        estimate = result.get("estimated_cost_usd")
        observation = client.start_observation(
            name=case["id"],
            as_type="generation",
            trace_context={"trace_id": trace_id},
            model=result["model"],
            input={
                "question": result["question"],
                "rubric": {
                    f"criterion_{index}": criterion
                    for index, criterion in enumerate(case["criteria"], start=1)
                },
                "evidence_sections": case["evidence_sections"],
                "document": dataset["document"],
            },
            output=result["answer"],
            metadata={
                "run_id": run["run_id"],
                "dataset_id": dataset["id"],
                "category": case["category"],
                "original_latency_ms": result["latency_ms"],
            },
            usage_details={
                "input": result["usage"]["input_tokens"],
                "output": result["usage"]["output_tokens"],
            },
            cost_details={"total": estimate} if estimate is not None else None,
        )
        observation.end()
        traces.append((case["id"], trace_id))
    client.flush()
    return traces


def main() -> int:
    parser = argparse.ArgumentParser(description="Send saved EvalLoop answers to Langfuse for review.")
    parser.add_argument("run", type=Path, help="Saved JSON file under evals/runs")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    settings = {
        name: os.getenv(name, "").strip()
        for name in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL")
    }
    missing = [name for name, value in settings.items() if not value]
    if missing:
        parser.error(f"Set {', '.join(missing)} in the root .env.")

    try:
        run = json.loads(args.run.read_text(encoding="utf-8"))
        dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
        client = Langfuse(
            public_key=settings["LANGFUSE_PUBLIC_KEY"],
            secret_key=settings["LANGFUSE_SECRET_KEY"],
            base_url=settings["LANGFUSE_BASE_URL"],
        )
        if not client.auth_check():
            parser.error("Langfuse authentication failed. Check the project keys and base URL in .env.")
        traces = export_run(client, run, dataset)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(f"Could not export run: {error}")

    for case_id, trace_id in traces:
        print(f"{case_id}: {client.get_trace_url(trace_id=trace_id) or trace_id}")
    print(f"Submitted {len(traces)} saved answers. Check the Tracing page before adding them to a queue.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
