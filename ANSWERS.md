# Submission Summary and Run Guide

## Parts reached and completed

**Parts reached: A, B, C** (Part C was implemented and evaluated **post the 5 hour limit**; Qwen3 8B matched 15/20 Finance wordings.)

## Part 1 Implementation

- **Part A:** Implemented and verified against the bundled client. A different compatible `CLIENT_URL` was not available to test.
- **Part B:** Implemented; all eight go-live checks passed.
- **Part C:** Finance configuration, account search, model-loop protections, checks, and evaluation were implemented. Qwen3 8B matched 15 of 20 Finance wordings; the remaining model errors are documented in `EVALS.md`.

## Part 2

**What was wrong**

1. deployment/config.json (line 8) - requester eligibility and access aligned with access rules. to ensure only eligible staff accessed  files
2. connector/crm.py (line 21) - safer sign-in and renewals, secret values excleded from logs. To keep CRM authentication reliable and prevent leaks
3.  agent_platform/runtime.py (line 85) - validate tool names, parameters, types. To reject malformed model calls safely
4. agent_platform/runtime.py (line 108) - apply access rules per record. to prevent unauthorized access to records
5. agent_platform/runtime.py (line 335) - handles request-level failures and preserves failure status. to prevent losing entire day when one request fails
6. agent_platform/health.py (line 8) - counts calls, failed, retried, calls per request. to provide measurements for health report and launch decisions
7. deployment/health.py (line 12) - write a report of status totals, unavailable sources, alerts and the call counts. To give a go-live report afte each run
8. deployement/finance_agent.json - add finance only eligibility, finance rules, tool definitions and instructions. Give Finance the required capabilities while keeping other teams' restricted documents inaccessible
9. agent_platform/runtime.py (line 247) - validates model replies and accepts only exact facts from records. Keeps hallucinating model outputs out of results.
10. agent_platform/runtime.py (line 280) - requires a successful data-source lookup before accepting not_found
11. finance_checks.py (line 55) - tests Finance access, search, model-loop failures, fabricated facts, and source outages. To verify the Finance runtime's safety behavior.

The hardest issue to spot was the runtime treating a model’s not_found answer as trustworthy when it hadn’t even successfully queried any data source. That could turn a skipped or failed lookup into a false “nothing found.” I found it while reviewing the Qwen2.5 3B Finance run: F18 returned an empty answer during a document-store outage. I added a guard in [agent_platform/runtime.py:280] so not_found requires a successful data-source lookup; otherwise, the request becomes source_unavailable.

**An incident note.**

To the Operations Lead,

During the Finance agent evaluation, the model returned “not found” without checking the relevant source. That could have caused Finance staff to miss billing or account information. I changed the runtime so it only accepts “not found” after a successful data-source lookup; otherwise, it reports the source as unavailable. I also added a check for this behavior.

**The first week after go-live.**

In the first week, I’d watch answer and refusal rates, unavailable sources, retries, latency, call counts, and samples of answers checked against CRM and document records. I’d pause the agent if it gave access to restricted data, returned facts that were not in the source, or repeatedly reported empty answers during source failures. I’d want the platform to provide a standard, tested connector contract for pagination, authentication renewal, retries, and failure reporting, plus a reusable go-live test harness for each new client.

## Run instructions

Run these commands from the repository root. Each run writes its results to the output folder named in the command.

### Part A — Run the staff agent

```bash
python3 run_day.py day out
python3 check_format.py out
```

With `CLIENT_URL` unset, the runner starts the bundled local service for the day set. If `CLIENT_URL` is set, the runner uses that service instead. The alternate-client URL was not available for verification here.

### Part B — Run the go-live checks

```bash
python3 go_live_checks.py
```

The checks use the client service and its sandbox. A passing run prints a JSON summary as the final line and exits with status 0.

### Part C — Run the Finance agent

Ollama must be installed and running, and the selected model must be available locally. Qwen3 8B was used for the retained run.

```bash
ollama pull qwen3:8b
OLLAMA_MODEL=qwen3:8b python3 run_day.py finance out-finance-qwen3-8b deployment/finance_agent.json
python3 check_format.py out-finance-qwen3-8b
```

To run the deterministic Finance safety checks:

```bash
python3 finance_checks.py
```

The Finance results, health report, and model run log are in `out-finance-qwen3-8b/`. `EVALS.md` compares the retained Qwen3 8B run with the earlier Qwen2.5 3B run.

Model used: Qwen2.5 3B and Qwen3 8B locally through Ollama; the retained Finance run uses Qwen3 8B.

AI coding tools: I used Codex to inspect the repository, implement changes, and run checks. I reviewed the changes and results in the workspace.

Least sure: requiring one successful data-source call before `not_found` does not prove that the model queried every source relevant to the request.

With more time: test against a second compatible `CLIENT_URL`, improve Finance tool selection and evaluate more unseen phrasings, then record the required walkthrough.
