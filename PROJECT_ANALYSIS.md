# Stepwise Implementation Proposal and Checklist

Use this checklist in order. The README recommends finishing Parts A and B first, then starting Part C if time remains. Track the five-hour limit and reserve time for the required written answers and recording.

## Part A — Core deployment

- [ ] **Acceptance requirement: work with any compatible client service URL.** The only client-specific change during evaluation is `CLIENT_URL`; the deployment must discover all client data and credentials through that service and require no code or config edits.

1. [x] **Fix API response and retry handling** in `connectors/base.py`.
   - [x] Treat 200 and 404 as answered responses. Raise `SourceUnavailable` when retries are exhausted instead of returning a fabricated empty response.
   - [x] Interpret `retry_after` in seconds, honor `max_wait_seconds`, and do not wait after the final attempt.
   - [x] Confirm units and paging behavior against the actual client API contract; the current helper’s milliseconds assumption conflicts with the client documentation.
   - [x] Validate response shape/status before reading `item`, `items`, or cursor fields; make connector methods preserve the distinction between a valid 404 and malformed/unavailable response.
   - [x] **Test:** successful empty 200, 404, transient 429/503/504 then success, persistent failure, `retry_after` beyond remaining budget, and no `retry_after`. Check status, simulated time, and call count. A failed source must never become an answered empty result.

2. [x] **Repair CRM authentication and remove secret logging** in `connectors/crm.py`.
   - [x] Handle failed sign-in and renewal responses safely; pass renewal through on 401; remove access and refresh tokens from logs.
   - [x] **Test:** sign-in failure, token expiry, 401 then successful renewal, failed renewal, short token lifetime, and scan output files to confirm no tokens or secrets appear.

3. [x] **Correct requester identity and directory cache behavior** in `deployment/config.json` and `connectors/directory.py`.
   - [x] Require `active: true` rather than `mailbox_enabled: true`; cache by normalized full email address rather than local part.
   - [x] Keep directory-entry visibility separate from agent eligibility: active status controls whether someone may ask; any active staff member may still look up directory entries for people who left.
   - [x] **Test:** active staff with disabled mailboxes, departed staff with enabled mailboxes, unknown addresses, and distinct full addresses sharing a local part.

4. [x] **Align access rules with `ACCESS-RULES.md`** in the deployment config.
   - [x] CRM accounts, contacts, and notes follow owning team, not office. Documents follow document team; restricted documents also require a team lead. Finance exceptions belong in the Finance config.
   - [x] Ensure every CRM note rule actually checks `owner_team`; a rule with no constraints would allow all notes.
   - [x] **Test:** same team across offices, different teams in the same office, internal/team/restricted documents, and lead versus employee.
   - [x] Test model requests for inaccessible records and treat document instructions as untrusted.

5. [x] **Fix CRM pagination and contact call volume** in `connectors/crm.py`.
   - [x] Follow the client’s actual cursor contract, remove overlap only if the contract guarantees it, guard against repeated cursors, and avoid a per-contact account lookup where possible.
   - [x] **Test:** page sizes 1, 2, and 5; compare sandbox-derived account/contact IDs; exercise a later-page failure and repeated cursor; no missing or duplicate IDs in those scenarios.
   - [x] Test 0, 1, exact-page, and page-plus-one records and invalid cursors.
   - [x] Treat `retry_after` as seconds; cap total wait per call at `max_wait_seconds`; treat 404 as a valid answer; retry other unsuccessful statuses only within attempt and wait limits, then raise `SourceUnavailable`.

6. [x] **Harden request execution and result statuses** in `agent_platform/runtime.py`.
   - [x] Handle directory and request-level exceptions without aborting the whole day. Keep `source_unavailable` ahead of partial results. Distinguish successful empty results, refusal, and source failure. Invalid scripted calls must not become successful empty answers.
   - [x] Validate tool arguments safely, including unknown configured types and exact Python types (`bool` must not pass as `integer`); malformed config or calls must not crash the whole run.
   - [x] Make deployment-root connector imports use the selected `DEPLOYMENT_ROOT`, including tests that switch roots in one process.
   - [x] Sanitize tool arguments and exception text in logs so model-controlled input or connector errors cannot leak secrets.
   - [x] Keep `CLIENT_URL`, `DEPLOYMENT_ROOT`, and `MODEL_DRIVER` seams working; verify the selected config and connector package are the ones used end-to-end.
   - [x] For mixed allowed/denied data, define refusal behavior based on what was requested; do not infer intent solely from the fact that some records were withheld.
   - [x] For a specific inaccessible target, return `refused` even if unrelated allowed records were also fetched. For a broad list request, return `answered` with accessible matching records when any are visible; return `refused` when all requested matching data is inaccessible. Always filter each record independently.
   - [x] **Test:** failed directory lookup followed by later successful requests, successful empty response, denied-only request, mixed allowed/denied request (specific target and broad list), invalid scripted calls, and source failure after partial data.

7. [x] **Verify all 14 day requests individually.**
   - [x] Run the bundled day and confirm `results.jsonl` has 14 entries; `check_format.py` accepts the output.
   - [x] Derive expected status and visible record IDs from `ACCESS-RULES.md` and sandbox client data; compare every result with that expectation. All 14 matched.
   - [x] Inspect all statuses and IDs, not only aggregate counts, and confirm each expected result.

8. [ ] **Confirm client portability.**
   - [x] Static review: route client interactions through `client/` wrappers and use the current `CLIENT_URL`; no hard-coded host, port, credential, record ID, team list, or client-specific value was found in deployment/connectors/runtime.
   - [x] Static review: obtain requests and system data through the service connection; no reads or embedded values from `client_env/`, `requests/`, `model/`, or `service/` were found in deployment/connectors/runtime.
   - [x] Static review: paging follows returned cursors and runtime behavior uses API responses/configuration rather than the pack's data or page-size assumption.
   - [ ] Test a different compatible `CLIENT_URL` with no code/config changes; that service is not available in this workspace.
   - [x] **Tested locally:** smaller page size, short token lifetime, and tighter rate limits; persistent throttling produced `source_unavailable` results instead of false empty answers.
   - [x] Test maintenance/outage windows and confirm correct statuses and bounded retries.

## Part B — Health report and go-live checks

1. [x] **Add centralized call accounting.**
   - [x] Count calls, failed calls, and retries for each system, including requester directory lookups, sign-in/refresh calls, and repeats after token renewal. Count only statuses other than 200/404 as failed, per the README.
   - [x] **Tested:** compared exact calls, failed calls, and retry counts with sandbox records for success, retry, 404, sign-in, proactive renewal, the explicit 401 → refresh → repeated-call flow, and persistent failure. The CRM repeat after 401 counts as a retry; the refresh call does not.

2. [x] **Write `health.json` after every run.**
   - [x] Include system counts, request status totals, one unavailable entry per unavailable request, launch-gate metrics, and alerts. An unavailable source must produce at least a page alert.
   - [x] Include a `warn` or `page` alert policy for degraded but recovered sources, and write the report atomically to avoid a stale/missing `health.json` on successful generation.
   - [x] **Tested:** checked exact answered/refused/source-unavailable totals, 404 as a successful call, recovered-failure warning, unavailable request entry, and page alert against sandbox call records.

3. [x] **Implement the launch gate.**
   - [x] Use nearest-rank p95: sort request durations and select position `ceil(0.95 × n)`, one-based. The gate passes only when p95 is at most 150 seconds and no request makes more than 25 system calls.
   - [x] **Tested:** p95 at 150 and above 150 seconds; call counts 25 and 26; one-request and 20-request sets. The sandbox suite also exercised identity/auth calls and retry wait in request timing and call totals.

4. [x] **Create `go_live_checks.py`.**
   - [x] Test config, connectors, access, retry/failure behavior, paging, and other runtime behavior through `runtime.build_tools`, `runtime.run_day`, and `runtime.may_see`. Use sandbox-provided data to derive expectations, not hard-coded local client values.
   - [x] Check invariants: access decisions, successful-empty versus failed-source outcomes, retry attempt/wait budgets, token renewal, complete pagination, exact call counts, and behavior under alternate sandbox settings.
   - [x] Reset sandbox settings before each scenario and restore baseline state at the end.
   - [x] Derive expected pagination records from sandbox data rather than hard-coded client IDs.
   - [x] **Tested:** all eight current checks pass on the working deployment. Temporary broken deployments for access, retry limits, pagination, and missing health reporting each caused the expected check to fail.

5. [x] **Verify command output and deployment-root behavior.**
   - [x] `python3 go_live_checks.py` is implemented to exit 0 only if every check passes and print the required JSON summary as its last line. It loads the deployment selected by `DEPLOYMENT_ROOT`.
   - [x] **Tested:** the current suite passes against the default and a copied separate `DEPLOYMENT_ROOT`; summaries parse, and broken deployment copies fail as expected.
   - [x] **Format-tested:** `python3 check_format.py <out folder>` and `python3 check_format.py --go-live-report` both accepted generated outputs. Treat these as format checks only; separately assert semantic correctness, safety, and truthful metrics.

## Part C — Finance agent

1. [x] **Add the Finance agent configuration** at `deployment/finance_agent.json`.
   - [x] Include Finance-only active requester eligibility, required tool names/parameters/descriptions, and correct access policy: accounts and contacts allowed, notes denied, plus directory and document rules.
   - [x] **Tested:** active Finance and non-Finance requesters, Finance account/contact access, note denial, and document classifications. The sandbox has no departed Finance person, so inactive Finance eligibility was tested with a synthetic identity through the runtime predicate.

2. [x] **Add CRM account search** in `connectors/crm.py` and the Finance config.
   - [x] Implement paginated search using the client API and declare `crm_search_accounts` with the required `text` parameter.
   - [x] **Tested:** case-insensitive matches, no matches, multiple pages, and transient/persistent CRM outages.

3. [x] **Harden `run_with_model()`** in `agent_platform/runtime.py`.
   - [x] Validate driver reply structure, tool calls, outcomes, fact fields, and types. A fact is allowed only if its record was shown to this requester in this request and its field/value exactly matches that record.
   - [x] Treat model exceptions, malformed replies, invalid facts, and turn exhaustion as `source_unavailable`, never `not_found`. Source failure must override partial answers. `refused` and `not_found` outcomes must not include facts.
   - [x] Map valid `found` to an answered result with verified facts; valid `not_found` to answered with empty facts only when all relevant source calls succeeded and no matching record/field was found; map valid `refused` to refused. Reject unknown outcomes and inconsistent outcome/fact combinations.
   - [x] If any needed source or model call fails, return `source_unavailable` even if earlier calls found partial data. Accept facts only when their record was shown in this request and the field/value exactly matches it.
   - [x] Require at least one successful data-source lookup before accepting a `not_found` answer; otherwise return `source_unavailable` so a model cannot silently skip retrieval and claim an empty result.
   - [x] **Tested:** valid outcomes, fabricated IDs/fields/values, facts reused across requests, malformed replies, invalid outcomes, unknown tools, bad arguments, driver exceptions, turn exhaustion, source failure after partial data, and `not_found` both with and without a successful empty lookup.

4. [x] **Protect model credentials and tool results.**
   - [x] Use local Ollama so no hosted key is stored; filter records before sending them to the model and enforce access in runtime code regardless of model instructions.
   - [x] Make the chosen driver handle HTTP/API errors and malformed provider responses by raising a controlled error for the runtime to convert to `source_unavailable`; keep timeouts bounded and never log authorization headers.
   - [x] **Tested:** scanned the Finance output for token/key patterns, exercised a hostile document text and a forbidden document request, and verified no inaccessible record or fabricated fact reaches the result.

5. [x] **Run and evaluate the Finance agent.**
   - [x] Run the 20 Finance requests with local Ollama Qwen2.5 3B, Qwen3 8B, and Qwen3.5 4B. `EVALS.md` records all three results per wording and the prompt/parser/runtime changes. The runs matched expected status and facts for 3/20, 15/20, and 5/20 wordings respectively. A prior F18 run produced a false empty answer; a runtime guard now returns `source_unavailable` if the model claims `not_found` without a successful data-source lookup. The Qwen3.5 4B run exercised the docstore outage and returned `source_unavailable`.
   - [x] Record the expected outcome/facts for all 12 cases and all 20 wordings from sandbox data and access rules.
   - [x] **Tested:** ran alternate wordings and the connection test model independently. The connection model produced a verified Finance fee fact.

## Cross-part completion checks

- [ ] Stay within the README’s five-hour limit; prioritize A and B before C and reserve time for required deliverables.
- [ ] Confirm `CLIENT_URL` portability and absence of local-data dependencies.
- [ ] Inspect logs, results, health report, and eval artifacts for secrets.
- [ ] Record what remains unfinished honestly if the time limit is reached.
- [ ] Prepare `ANSWERS.md` in your own words: first line lists parts reached; answer all three prompts in 150 words or fewer each; include the four requested model/AI/uncertainty/time lines.
- [ ] Prepare the required short screen recording in the specified order: run the day, show checks and Finance run if reached, explain a fix, and show a defect with its code fix.
- [ ] Confirm the submission contains the final day output, required Part B/Part C artifacts if reached, run commands, and a recording link.

## Review note

This checklist covers the defects and explicit requirements identified from the current repository and README. It cannot guarantee that every hidden evaluation defect is covered; the README specifically says the checks will be run against broken deployments with defects not shown in this pack. Build go-live checks around general invariants (policy, response semantics, budgets, pagination, and portability), not only the observed examples.
