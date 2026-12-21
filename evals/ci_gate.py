import argparse
import json
import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import anthropic
from dotenv import load_dotenv

from evals.judge_item import CALIBRATION, MODEL, Verdict
from evals.run import ROOT
from langfuse import Langfuse


DATASET = Path("evals/datasets/acme-vacation-v1.json")
TOLERANCE = 3


def collect(checkout, interpreter, dataset, document):
    env = dict(os.environ)
    for key in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL"):
        env[key] = ""
    worker = Path(__file__).with_name("ci_worker.py")
    process = subprocess.run(
        [interpreter, str(worker)],
        cwd=checkout,
        input=json.dumps({"document": document, "cases": dataset["cases"]}),
        text=True,
        encoding="utf-8",
        stdout=subprocess.PIPE,
        env=env,
        check=True,
        timeout=600,
    )
    return json.loads(process.stdout)


def grade(answers, cases, prompt, client):
    grades = {}
    for case in cases:
        case_id = case["id"]
        for criterion in case["criteria"]:
            system, user = prompt.compile(
                question=case["question"],
                answer=answers[case_id]["answer"],
                criterion=criterion["description"],
            )
            response = client.messages.parse(
                model=MODEL,
                max_tokens=1024,
                system=system["content"],
                messages=[user],
                output_format=Verdict,
            )
            if response.parsed_output is None:
                raise ValueError(f'No judge verdict for {case_id}/{criterion["id"]}.')
            grades[case_id, criterion["id"]] = response.parsed_output
    return grades


def compare(baseline, candidate):
    if not baseline or baseline.keys() != candidate.keys():
        raise ValueError("Both runs must have the same nonempty set of scored criteria.")
    total = len(baseline)
    base_passes = sum(grade.approved for grade in baseline.values())
    candidate_passes = sum(grade.approved for grade in candidate.values())
    drop_numerator = (base_passes - candidate_passes) * 100
    drop = Decimal(drop_numerator) / total
    passed = drop_numerator <= TOLERANCE * total
    return base_passes, candidate_passes, total, drop, passed


def main():
    parser = argparse.ArgumentParser(description="Compare the base and candidate Q&A quality.")
    parser.add_argument("--baseline", required=True, type=lambda value: Path(value).resolve())
    parser.add_argument("--candidate", required=True, type=lambda value: Path(value).resolve())
    parser.add_argument("--baseline-python", default=sys.executable)
    parser.add_argument("--candidate-python", default=sys.executable)
    args = parser.parse_args()
    if not (args.baseline / DATASET).is_file() or not (args.baseline / "backend/app.py").is_file():
        parser.error("The base commit has no EvalLoop app and dataset. Land the initial setup on main first.")
    load_dotenv(ROOT / ".env")
    for key in ("ANTHROPIC_API_KEY", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL"):
        if not os.getenv(key, "").strip():
            parser.error(f"Missing {key}.")
    dataset = json.loads((args.baseline / DATASET).read_text(encoding="utf-8"))
    document = (args.baseline / dataset["document"]).read_text(encoding="utf-8")
    prompt = Langfuse().get_prompt(CALIBRATION, version=1, type="chat")
    print("Collecting base answers.", flush=True)
    baseline_answers = collect(args.baseline, args.baseline_python, dataset, document)
    print("Collecting candidate answers.", flush=True)
    candidate_answers = collect(args.candidate, args.candidate_python, dataset, document)
    with anthropic.Anthropic(timeout=40, max_retries=1) as client:
        baseline = grade(baseline_answers, dataset["cases"], prompt, client)
        candidate = grade(candidate_answers, dataset["cases"], prompt, client)
    before, after, total, drop, passed = compare(baseline, candidate)
    summary = [
        "## EvalLoop quality gate",
        "",
        "| Version | Criteria passed | Score |",
        "| --- | ---: | ---: |",
        f"| Main | {before}/{total} | {100 * before / total:.2f}% |",
        f"| Pull request merge | {after}/{total} | {100 * after / total:.2f}% |",
        "",
        f"**{'PASS' if passed else 'FAIL'}**. Score drop: {drop:.2f} percentage points. Tolerance: {TOLERANCE} points.",
        "",
        f"Dataset: `{dataset['id']}`. Judge: `{MODEL}`, prompt version 1.",
    ]
    regressions = [key for key in baseline if baseline[key].approved and not candidate[key].approved]
    if regressions:
        summary.extend(["", "Newly failing criteria", ""])
        summary.extend(f"- `{case}/{criterion}`" for case, criterion in regressions)
    text = "\n".join(summary) + "\n"
    print(text)
    if summary_path := os.getenv("GITHUB_STEP_SUMMARY"):
        with Path(summary_path).open("a", encoding="utf-8") as file:
            file.write(text)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
