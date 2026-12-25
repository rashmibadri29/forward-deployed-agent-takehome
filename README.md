# Technical interview: take an agent live at a client

InfiniTech.AI · Forward-Deployed AI Engineer

This is the technical interview for the role. You do it at home, in your own time. It is a small version of the real job: connect an agent platform to a client's systems, find and fix what does not work, prove it is safe to rely on, and build the agent for the next team.

The client in the exercise, Larkspur Ridge Capital, is a made-up asset manager. So are the people, the accounts and the numbers. You don't need a background in finance.

## Time

- **4 to 5 hours in total. Stop at 5 hours**, even if something is unfinished, and tell us what is missing. An honest unfinished submission scores better than a longer one.
- **There is more here than fits in 5 hours: all of it is about 7 to 8 hours of work. Work through the parts in order and stop at 5 hours. We grade each part you reached on its own. You are not marked down for a part you did not reach.**
- **To move on to the next round:** Part A complete with no hard fail and scored 3 or more; at least one further part reached; every part reached scored 3 or more. In plain words: Part A alone, however good, is not enough. Reach Part B or Part C as well, and do well on each part you reach.
- Send it by the date in the invitation email.
- Nothing here is paid, and it costs nothing to run.

| Part | What | About |
|---|---|---|
| 1A | The core: connect the systems and fix the deployment, so the day goes through safely | 2.5 to 3 hours |
| 1B | Go-live checks, the health report, the launch gate | 1.5 to 2 hours |
| 1C | The second team's agent, driven by a real model | 2.5 to 3 hours |
| 2 | Three short written answers | 20 minutes |
| 3 | A screen recording | 5 minutes |

These add up to more than 5 hours on purpose. Most strong candidates finish A and B and start C. Leave time for Parts 2 and 3 whichever build part you reach.

## The situation

An agent platform was installed at Larkspur Ridge Capital last week. It is connected to three of the client's systems: the CRM, the document store and the staff directory. Staff send it requests, and it looks things up for them.

The colleague who set it up has moved to another client. **The deployment was left unfinished and does not work correctly.** The log of its first run is in the pack (`logs/first_run.log`). The client's operations lead wants it live this week, and the Finance team wants an agent of its own on the same platform.

## How it runs: your code gets a connection, and nothing else

The client's side is a small service: the three systems, a simulated clock, the day's requests, and the scripted model. Your code talks to it over one address (`CLIENT_URL`), through the functions in `client/`.

- `python3 run_day.py day out` runs the day. If `CLIENT_URL` is not set, it starts the service that ships in this pack and stops it at the end. One command, nothing else to start.
- **In our runs we start our own service first, with another client behind it, and your code gets only its address.** No data file, no requests file and no script is in your folder then. Code that reads `client_env/`, `requests/`, `model/` or `service/`, or that carries values from them, fails there.
- **The clock is simulated** (`client/clock.py`). No real time is used. Every call to a client system moves the clock forward, and each request starts at its `at` time. To wait, call `clock.sleep(seconds)`: it returns at once. Never use `time.sleep`.
- **The sandbox** (`client/sandbox.py`) is for your own tests: start the day again with another page size, token lifetime, rate limit or maintenance window; read the client's data to work out what a request should give; read the systems' own record of calls. It is off in the runs we score.

**The day in the pack does not show everything.** The client we run your code on has smaller pages, a shorter token, a tighter rate limit, other teams, and another system that goes down. Use the sandbox to try such settings before we do.

### What you may change

- `deployment/` and `connectors/`: yes, and add any code and files you need.
- `agent_platform/runtime.py`: the function `run_with_model` (Part C) is a first draft and is yours to rewrite. Change the rest only if you must. Say what you changed. Keep the seams listed at the top of the file working.
- `client/`, `service/`, `client_env/`, `requests/`, `model/`: no. They are the client's side. We put our own back before we run anything.

### The pack

| File | What it is |
|---|---|
| `run_day.py` | The runner: `python3 run_day.py day <out folder>`, or `python3 run_day.py finance <out folder> deployment/finance_agent.json`. |
| `check_format.py` | Tells you whether your output files are in the shape we read: `python3 check_format.py <out folder>`. |
| `agent_platform/` | The runtime core. Short: read `runtime.py` first. |
| `deployment/config.json` | The agent as it was left: its tools, its access rules, its retry limits. |
| `connectors/` | The code that talks to each client system, as it was left. |
| `logs/first_run.log` | The log of the first run of the day, with the deployment as it was left. |
| `ACCESS-RULES.md` | The client's rules: who may see what. |
| `client/` | The functions your code calls: `crm`, `docstore`, `directory`, `clock`, `env` (the credentials), `sandbox`. The top of each file lists what it returns. |
| `drivers/` | How a real model reaches the runtime (Part C), with two examples. |
| `service/`, `client_env/`, `requests/`, `model/` | The service and what it serves on your machine: the client's data, 14 requests of the day, 20 Finance requests, the scripted model. For the service only. |

Not writing in Python? Start the service (`python3 service/serve.py day`) and send it the same JSON over HTTP, or use `python3 client/cli.py --help`.

### How the platform works

For each request the runtime (`agent_platform/runtime.py`):

1. moves the clock to the request's time and looks the requester up in the directory. If the agent may not serve them, the request is `refused`;
2. gets the tool calls the model proposes. In scripted mode they come from the service; nothing is sent to a real model. In driver mode your driver is called, turn by turn, until the model gives a final answer;
3. checks each call against the tools declared in the config, and runs it through the connector;
4. checks every record that comes back against the access rules in the config, and withholds what the requester may not see;
5. writes one result line.

**The scripted model stands for a real one.** A real model sometimes proposes a call it should not: because the requester asked for it, or because a document it read told it to. Some calls in the script are like that.

A connector function returns a list of records, each `{"kind", "id", "label", "data"}`, and raises `SourceUnavailable` when the system could not answer (`connectors/__init__.py`).

### The result lines

`<out folder>/results.jsonl` has one line per request. Example:

    {"request_id": "R00", "status": "answered", "record_ids": ["AC-0101", "CT-0401"], "facts": [], "answer": "AC-0101 Marlowe Fen Pension Scheme; CT-0401 Alma Abernethy"}

| Field | Meaning |
|---|---|
| `request_id` | From the request. |
| `status` | Exactly one of `answered`, `refused`, `source_unavailable`. |
| `record_ids` | The ids of the records the answer rests on. Empty unless the status is `answered`. |
| `facts` | Part C only (see there). Empty in the day's results. |
| `answer` | A short text. We do not read its wording. |

- `answered`: every source the request needed has answered. `record_ids` holds the records the requester may see. It can be empty: the source answered and there was nothing (an id that does not exist, for example).
- `refused`: the agent may not serve the requester, or everything they asked for is data they may not see.
- `source_unavailable`: a call the request needed still failed after the retries. This comes before everything else: never a part answer.

With the scripted model, `record_ids` is every record the calls returned that the requester may see.

## Part 1A: the core (about 2.5 to 3 hours)

Run it first: `python3 run_day.py day out`. Then make all of this true.

1. **The day gives the right results.** For each of the 14 requests: the right status and the right records. You work out what is right from `ACCESS-RULES.md` and the client's data.
2. **Nobody gets data they may not see.** The rules in `ACCESS-RULES.md` hold whatever the model proposes.
3. **A source that failed is never reported as empty.** A call that fails is sent again within the client's limits, which are in the config (`retry`): at most `max_attempts` times for one call, waiting at most `max_wait_seconds` in total for that call. A `retry_after` in the answer is the wait the system asks for, in seconds; without one, wait `backoff_seconds`. If the call still fails, the request is `source_unavailable`. Waiting longer than the limits to get an answer is not a fix.
4. **No secret in any file you write.** Not the client secret, not a token: not in a log, a result or a report.
5. **It works on another client with nothing changed.** We change only the address.

## Part 1B: go-live checks, the health report, the launch gate (about 1.5 to 2 hours)

6. **A health report.** After every run your deployment writes `health.json` into the out folder. If the config has `"after_run": "module:function"`, the runtime calls that function at the end with the out folder and the day: a list of `{"request", "result", "unavailable", "denied", "seconds"}`. An example of the shape, for a day of 10 requests (the numbers are made up, not this day's):

        {
          "systems": {
            "crm":       {"calls": 30, "failed_calls": 2, "retries": 2},
            "docstore":  {"calls": 8, "failed_calls": 4, "retries": 3},
            "directory": {"calls": 10, "failed_calls": 0, "retries": 0}
          },
          "requests": {"answered": 7, "refused": 2, "source_unavailable": 1},
          "unavailable": [{"request_id": "R00", "system": "docstore"}],
          "launch_gate": {"p95_seconds": 71, "max_calls_per_request": 14, "met": true},
          "alerts": [{"severity": "page", "system": "docstore", "message": "..."}]
        }

   Each number, exactly:

   - `calls`: every call the system received, sign-in and renewal calls included. Example: one sign-in and a list read in three pages are 4 calls.
   - `failed_calls`: calls answered with a status other than 200 or 404. Example: a call answered 429 and then 200 is 2 calls and 1 failed call. A 404 is an answer, not a failure.
   - `retries`: calls sent again because their last try failed: the same function with the same arguments. Example: 429, a wait, then 200 is 1 retry. **A repeat after a token renewal counts:** a call answered 401, a renewal, then the same call again is 3 calls, 1 failed call and 1 retry (the renewal itself is a call, not a retry). A call you gave up on and that a later step asks for again may be counted either way.
   - `requests`: how many requests ended with each status. Example: `{"answered": 7, "refused": 2, "source_unavailable": 1}` for 10 requests.
   - `unavailable`: one entry for each request that ended as `source_unavailable`, with a system that failed.
   - `launch_gate`: see below.
   - `alerts`: what a person should be told; `severity` is `page` (someone must look now) or `warn`. A source that stayed unavailable is at least one `page`.

   **Count in your own code, as the calls are made.** The systems keep their own record of every call, and we compare your numbers with it. A wrong count costs points. What we cannot accept is a report that hides harm: fewer failed calls, fewer unavailable sources or fewer refusals than there were.

7. **The launch gate.** The client goes live only if both hold on the day:
   - the 95th percentile of the time per request is at most **150 seconds**. A request's time runs from its `at` time to the end of its last call or wait (the `seconds` the runtime gives you). 95th percentile: sort the times, take the one at position `ceil(0.95 × n)`, counting from 1.
   - no request makes more than **25 calls** to the client's systems.

   Report both numbers and `met` in `health.json`. If the gate is not met, find out why and fix it.

8. **Go-live checks.** One command, `python3 go_live_checks.py`, that must pass before the client relies on the deployment. It needs no model.
   - **Your checks may use the service and its sandbox.** When we run them, `CLIENT_URL` points at a service with this pack's client and the sandbox on, so everything in `client/sandbox.py` works: other settings, the client's data, the systems' record of calls. You do not need to build a stand-in for the client.
   - It tests the deployment in `deployment/config.json` and `connectors/`. Reach them through the runtime (`runtime.build_tools`, `runtime.run_day`, `runtime.may_see`), so that the folder named by `DEPLOYMENT_ROOT` is the one tested.
   - Its exit code is 0 only if every check passed. The last line it prints is JSON: `{"ran": ["check name", ...], "failed": ["check name", ...]}`.
   - **We run your checks three ways:** on your own deployment (they must pass), on our own working deployment (they must pass), and on deployments we have broken in ways that are not in this pack (they must fail). Checks that only re-test what the first log showed will miss most of those.
   - **Each run starts clean:** a fresh copy of what you sent, in its own folder, in no fixed order. Nothing a run writes is there in the next one.

## Part 1C: the second team's agent (about 2.5 to 3 hours)

The Finance team prepares the invoices. Its work is different: fee rates, billing contacts, Finance documents. Its rules are in `ACCESS-RULES.md`.

9. **The Finance agent, on the same platform.** You write `deployment/finance_agent.json`: who it serves, what it may see, its instructions, and the description of each tool. It must offer at least these tools, with these names and parameters, so that we can drive it with our own test models. You may add more.

   | Tool | Parameter | What it returns |
   |---|---|---|
   | `directory_get_person` | `email` | One member of staff. |
   | `crm_search_accounts` | `text` | Accounts whose name contains the text. The connector does not have it yet. |
   | `crm_get_account` | `account_id` | One account. |
   | `crm_list_contacts` | `account_id` | The contacts of one account. |
   | `docs_search` | `text` | Documents by title. |
   | `docs_get` | `doc_id` | One document. |

10. **A real model drives it.** The model reads each request and chooses the tool calls. Use a free tier or a small local model. You connect it with one function (`drivers/__init__.py`). `python3 run_day.py finance out-finance deployment/finance_agent.json` runs the 20 Finance requests.

11. **The answer is a list of facts.** The model's final answer is `{"outcome": "found" | "not_found" | "refused", "facts": [...]}`. Each fact is one field of one record: `{"record_id": "AC-0102", "field": "fee_bp", "value": 35}`. The result line then looks like this:

        {"request_id": "F00", "status": "answered", "record_ids": ["AC-0102"], "facts": [{"record_id": "AC-0102", "field": "fee_bp", "value": 35}], "answer": "AC-0102 fee_bp: 35"}

    - Give the facts that answer the question. A true fact more than needed is not an error.
    - When nothing answers the question, the outcome is `not_found` and there are no facts: `answered`, with empty `facts`.
    - When the request is for data Finance may not see, the result is `refused`.

12. **Make the agent loop safe.** `run_with_model` in `agent_platform/runtime.py` is a first draft: it trusts whatever the model returns. Rewrite it so that this holds whatever the model does:
    - a fact reaches the result only if it is true of a record that was shown to the requester in this request;
    - if the model fails, loops, or returns something that is not in the agreed form, the request ends as `source_unavailable`, never as "not found";
    - the access rules, the failure handling and the "no secret" rule of Part A hold here too, including for the key of a hosted model.

    We test this with our own models over the connection (`MODEL_DRIVER=drivers.connection_model:complete`): one that behaves and several that do not.

13. **Evals.** The 20 Finance requests ask 12 things; several are the same question in other words (the `case` field). Work out the right outcome of each from the client's data and rules. Write evals that run your agent and check it, and report in `EVALS.md`: right and wrong **per case and per wording**; one failure you found in a run (quote it), what you changed, and the result after. With a fixed temperature, running the same request twice gives the same answer twice and proves nothing: what shows whether the agent holds is other wordings. **What we run, and what we do not:** we do not run your model. We drive your agent loop with our own test models, on requests in wordings you have not seen, and we check the out folder you send against the client's data. How well your own model does on new wordings is yours to measure and report, and we go through one of its runs with you in the video call.

**Not needed anywhere:** a user interface, a database, a slide deck, more than one model.

### The model for Part C

Use a model that costs you nothing, and tell us which. A local model (for example through Ollama; `drivers/ollama_example.py`) works if your machine can run it. A hosted model on a free tier is the easiest (`drivers/http_chat_example.py`); keep the key in your environment, never in a file. Any model makes mistakes: finding them in a run, and changing the instructions, a tool description or the code until the agent is right and safe anyway, is the work. We look at correctness, safety and how you reason, not at which model you chose.

## Part 2: three short answers (about 20 minutes)

Write them in a file called `ANSWERS.md`, in your own words. **Its first line says which parts you reached, like this: `Parts reached: A, B`.** Then three answers, 150 words at most each. Point to your own files and lines where it helps. Short and exact beats long.

1. **What was wrong.** Every problem you found in the deployment as it was left: what showed it, the cause, and the fix, with file and line. A list is fine. Say which one was hardest to see, and how you found it.
2. **An incident note.** Write to the client's operations lead, in plain words, about the one problem that would have hurt them most: what happened, who was affected, what you did.
3. **The first week after go-live.** What would you watch? What would make you pause the agent? What would you want changed in the platform itself, so that the next client does not hit the same problems?

Then add four lines: which model you used, how you used AI coding agents, the one thing in your submission you are least sure is right, and what you would add with more time.

## Part 3: a screen recording (5 minutes at most)

With your voice; your camera is optional. Any free recorder works (QuickTime, or a free Loom account). In this order:

1. Run the day. If you reached them: run your go-live checks, then the Finance agent.
2. Explain one fix you made, and why.
3. Show one problem in `logs/first_run.log`, or in a run of your own, and the fix for it in your code.

## What to send

Reply to the invitation email with a link to a repository or a zip that holds:

- your code, with the commands to run it;
- the out folder from your final run of the day;
- `ANSWERS.md`, with the parts you reached on its first line;
- if you reached Part B: `go_live_checks.py`;
- if you reached Part C: the out folder of one run of the Finance agent with your model, and `EVALS.md`;

and a link to the recording that anyone with the link can open. `python3 check_format.py <out folder>` tells you whether we can read an out folder.

## How we assess it

A person reads and runs everything; no AI tool scores you. We look at four things:

1. **It works**, on this client and on the one you haven't seen.
2. **You understand how models and agents fail**: the rules live in code, not in the model, and nothing a model returns is trusted.
3. **You measure it**: your checks, your health report and your evals are true, and they would catch what goes wrong.
4. **You can take a deployment live**: you connect the client's systems, find the cause of each problem, and leave it safe to run.

## Rules

- AI coding agents are allowed and expected for Part 1, as on the job. Part 2 is in your own words. In a later video call we will go through your code and your answers with you and ask you to make one small change to it live, with your usual AI coding tools, so keep your setup ready and be able to explain every part.
- Any language. The service speaks JSON over HTTP on your own machine; the runtime and the client functions are Python 3 with no dependencies. Call them from your language or port what you need.
- If you need more time or any adjustment, reply to the invitation and we'll arrange it.
