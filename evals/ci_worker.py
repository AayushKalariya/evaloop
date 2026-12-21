import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient


def main():
    sys.path.insert(0, str(Path.cwd()))
    from backend.app import app

    inputs = json.load(sys.stdin)
    answers = {}
    with TestClient(app) as client:
        for case in inputs["cases"]:
            response = client.post(
                "/api/ask", json={"document": inputs["document"], "question": case["question"]}
            )
            if not response.is_success:
                raise RuntimeError(f'Case {case["id"]}: /api/ask returned HTTP {response.status_code}.')
            answer = response.json()
            if not isinstance(answer.get("answer"), str) or not answer["answer"].strip():
                raise RuntimeError(f'Case {case["id"]}: /api/ask returned an empty answer.')
            answers[case["id"]] = answer
    print(json.dumps(answers, ensure_ascii=True))


if __name__ == "__main__":
    main()
