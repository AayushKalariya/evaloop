import argparse

import anthropic
from dotenv import load_dotenv
from langfuse import Evaluation, Langfuse
from pydantic import BaseModel

from evals.run import ROOT


CALIBRATION = "judge-calibration/acme-vacation-criterion"
MODEL = "claude-haiku-5-5"


class Verdict(BaseModel):
    approved: bool
    reason: str


def agreement(*, output, expected_output, **kwargs):
    return Evaluation(
        name="acme-vacation-criterion-judge-output-correct",
        data_type="BOOLEAN",
        value=output["approved"] == expected_output["approved"],
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Score one item in the Langfuse calibration dataset.")
    parser.add_argument("item_id", help="Dataset item ID from Langfuse")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    langfuse = Langfuse()
    try:
        dataset = langfuse.get_dataset(CALIBRATION)
        item = next((entry for entry in dataset.items if entry.id == args.item_id), None)
        if item is None:
            parser.error(f"Item {args.item_id} was not found in {CALIBRATION}.")
        fields = ("question", "answer", "criterion")
        if not isinstance(item.input, dict) or any(
            not isinstance(item.input.get(key), str) or not item.input[key].strip()
            for key in fields
        ):
            parser.error("Input needs nonempty question, answer, and criterion strings.")
        if not isinstance(item.expected_output, dict) or type(item.expected_output.get("approved")) is not bool:
            parser.error('Expected Output needs a Boolean, such as {"approved": false}.')

        prompt = langfuse.get_prompt(CALIBRATION, version=1, type="chat")
        with anthropic.Anthropic(timeout=40, max_retries=1) as judge:
            def task(*, item, **kwargs):
                system, user = prompt.compile(**{key: item.input[key] for key in fields})
                response = judge.messages.parse(
                    model=MODEL,
                    max_tokens=300,
                    system=system["content"],
                    messages=[user],
                    output_format=Verdict,
                )
                if response.parsed_output is None:
                    raise ValueError("Judge returned no verdict.")
                return response.parsed_output.model_dump()

            result = langfuse.run_experiment(
                name="Acme judge calibration - single item",
                data=[item],
                task=task,
                evaluators=[agreement],
                max_concurrency=1,
            )
        row, = result.item_results
        if not isinstance(row.output, dict) or not row.evaluations:
            print("The experiment did not record a verdict and comparison. Check the Langfuse run.")
            return 1
        print(f'Expected: {item.expected_output["approved"]}')
        print(f'Judge:    {row.output["approved"]}')
        print(f'Match:    {row.evaluations[0].value}')
        print(f'Reason:   {row.output["reason"]}')
        return 0
    finally:
        langfuse.flush()
        if "result" in locals() and result.experiment_url:
            print(f"Experiment: {result.experiment_url}")


if __name__ == "__main__":
    raise SystemExit(main())
