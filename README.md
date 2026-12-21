# EvalLoop

The document Q&A app sends each question and its attached text or Markdown document to Claude Haiku. Each question is answered independently.

- [`frontend/`](frontend/) contains the React and TypeScript app. Start with [main.tsx](frontend/src/main.tsx).
- [`backend/`](backend/) contains the FastAPI app. Start with [app.py](backend/app.py).

## Run locally

Create a local `.env` in the repository root from [.env.example](.env.example) if it does not exist. Set `ANTHROPIC_API_KEY` to your Claude API key. `ANTHROPIC_MODEL` defaults to `claude-haiku-5-5`. Restart the backend after changing either value.

From the repository root, install dependencies and start the backend in PowerShell.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

In another terminal at the repository root, start the frontend.

```powershell
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run dev
```

Open [the local app](http://localhost:5173/), attach a UTF-8 `.txt` or `.md` file up to 50 KB, and submit a question. The backend reads the key from the git-ignored `.env` file.

## Run the Acme eval dataset

With the backend running, run the following from the repository root.

```powershell
.\.venv\Scripts\python.exe -m evals.run
```

[The runner](evals/run.py) reads the [six-case dataset](evals/datasets/acme-vacation-v1.json) and sends one request per case to `/api/ask`. It saves a dated JSON file under `evals/runs/` with the answers, model, HTTP round-trip latency, token counts, and estimated costs. The run directory is ignored by Git. A request failure is recorded against its case, and the command exits with a failure status if any case fails to get an answer.

Cost estimates use [Claude's standard Haiku 5.5 Messages API rates](https://platform.claude.com/docs/en/about-claude/pricing). An unknown model leaves the estimate blank. The run records answers for grading, so an API success only indicates that the app returned an answer.

[The first worked review](evals/grades/acme-vacation-first-review.json) captures three exact answers from one run and records a score and reason for each criterion. It is an assistant walkthrough for calibration practice.

## Review saved answers in Langfuse

The backend also traces new Q&A requests when the three `LANGFUSE_*` settings are present at startup. Each request has a `document-qa` trace and a nested `claude-answer` generation with timing, model, usage, and failure status. By default it sends operational metadata only. Set `EVALOOP_TRACE_CONTENT=true` to include question and answer text, which may contain excerpts from uploaded documents. The attached document itself stays out of live traces. Restart the backend after changing these settings.

Set `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, and `LANGFUSE_BASE_URL` in the root `.env` using your Langfuse project's keys and instance URL. Install the updated Python dependencies and export an existing run.

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m evals.export_langfuse evals/runs/20261221T053747896510Z.json
```

Use the path printed by the runner for other runs. The exporter sends the saved questions, answers, rubric criteria, and run measurements. The policy remains in [the repository](documents/acme-vacation-policy.md).

In Langfuse, create Boolean score configs named `criterion_1`, `criterion_2`, and `criterion_3`. Create an annotation queue using those configs. In **Tracing**, select the imported answers and add them to the queue. Open each item's input to see which rubric criteria apply. Score only the applicable fields and record your reason in the score comment. The numbered fields refer to the rubric on that item.

See the [Langfuse annotation queue instructions](https://langfuse.com/docs/evaluation/evaluation-methods/annotation-queues).

## Pull request quality gate

The [EvalLoop workflow](.github/workflows/eval-quality.yml) runs on same-repository pull requests targeting `main`. It tests the PR's proposed merge against the exact base commit. Each version runs its own FastAPI app, while the gate uses the dataset and policy from the base commit for both versions. The judge uses Claude Haiku 5.5 and version 1 of the Acme calibration prompt from Langfuse.

In GitHub, open **Settings → Secrets and variables → Actions** and add repository secrets `ANTHROPIC_API_KEY`, `LANGFUSE_PUBLIC_KEY`, and `LANGFUSE_SECRET_KEY`. Under **Variables**, add `LANGFUSE_BASE_URL`. The workflow runs code proposed by same-repository contributors with those secrets, so keep branch write access limited to trusted collaborators. Fork pull requests skip this job.

For the first rollout, land the initial app and dataset on `main` before requiring the check. An empty base branch cannot be scored. Once the check has run on GitHub, you can require **EvalLoop quality gate** in the ruleset for `main` if you want a failing result to block merging.

The check calculates the percentage of rubric criteria passed for each version and fails when the score drops by **more than 3 percentage points**. It writes both scores and newly failing criterion IDs to the Actions job summary. An API or judge failure also fails the check. The GitHub check reads the pinned prompt from Langfuse and puts its comparison in GitHub Actions.
