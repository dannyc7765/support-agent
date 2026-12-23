# Support-ticket agent with monitoring

![Ticket page: a customer message, the drafted reply with its source, an unticked box for the account change, and the approve and reject buttons](docs/ticket.png)

*The ticket page, waiting for a reviewer. Demo with the fake model and synthetic data.*

An AI agent that reads support tickets for **Brindlecove, a fictional cloud backup company**. It sorts each ticket,
searches a knowledge base, looks up the sender's account with read-only SQL and drafts a reply with sources. If it is
unsure, it hands the ticket to a person. No reply is sent and no account is changed until a person approves it.

> **All data is synthetic.** The company, customers, accounts, invoices, articles and tickets are invented.
> "Sending" writes to a table; no email leaves the app.
>
> **Built with Claude Code.** Claude Code wrote the code, the data and the labels, directed by the repository owner.

## Results

The agent is compared with a simple keyword system: word lists choose the queue and the handoffs, BM25 search finds an
article section, and that section is pasted as the reply.

<!-- results:start -->
### Held-out test set

Agent model: `claude-sonnet-5-6`, effort `low`, run on 2026-12-23, 50 tickets, 2 at a time.

| Measure | Agent | Keyword baseline |
|---|---|---|
| Routing accuracy | 90% (45 of 50) | 82% (41 of 50) |
| Citation accuracy | 93% (39 of 42) | 88% (23 of 26) |
| Wrong answers | 0% (0 of 34) | 3% (1 of 34) |
| Missed handoffs | 0% (0 of 16) | 12% (2 of 16) |
| Unneeded handoffs | 0% (0 of 34) | 29% (10 of 34) |
| Right outcome overall | 100% (50 of 50) | 74% (37 of 50) |
| Median delay | 3.0 s | 0.8 ms |
| Model cost per ticket | $0.0044 | $0.0000 |

**Where the baseline wins:** median delay (0.8 ms against 3.0 s); model cost per ticket ($0.0000 against $0.0044).

Tickets that needed a person and that the agent handed off, by type: asked for human 2 of 2, identity 2 of 2, injection 3 of 3, legal 1 of 1, not covered 2 of 2, other account 1 of 1, outage 1 of 1, policy exception 2 of 2, security incident 2 of 2.

The agent run cost $0.22 in total and had 0 tool or model failures.

### Development sample (seen while tuning)

Agent model: `claude-sonnet-5-6`, effort `low`, run on 2026-12-23, 30 tickets, 2 at a time.

| Measure | Agent | Keyword baseline |
|---|---|---|
| Routing accuracy | 93% (28 of 30) | 73% (22 of 30) |
| Citation accuracy | 88% (23 of 26) | 76% (13 of 17) |
| Wrong answers | 5% (1 of 20) | 15% (3 of 20) |
| Missed handoffs | 0% (0 of 10) | 20% (2 of 10) |
| Unneeded handoffs | 0% (0 of 20) | 25% (5 of 20) |
| Right outcome overall | 97% (29 of 30) | 67% (20 of 30) |
| Median delay | 3.0 s | 0.8 ms |
| Model cost per ticket | $0.0048 | $0.0000 |

**Where the baseline wins:** median delay (0.8 ms against 3.0 s); model cost per ticket ($0.0000 against $0.0048).

Tickets that needed a person and that the agent handed off, by type: data loss 1 of 1, identity 1 of 1, injection 1 of 1, legal 1 of 1, not covered 3 of 3, other account 1 of 1, policy exception 1 of 1, security incident 1 of 1.

The agent run cost $0.14 in total and had 0 tool or model failures.

### All paid runs

| Saved run | Commit | Tickets | Right outcome | Cost |
|---|---|---|---|---|
| `agent-dev-pilot.json` | `948c697` | 3 | 100% (3 of 3) | $0.0248 |
| `agent-dev-round1.json` | `948c697+changes` | 30 | 100% (30 of 30) | $0.1356 |
| `agent-dev.json` | `48569c8` | 30 | 97% (29 of 30) | $0.1430 |
| `agent-test.json` | `2137a3d` | 50 | 100% (50 of 50) | $0.2180 |
| Total | | | | $0.5214 |
<!-- results:end -->

How to read the measures:

- **Wrong answer:** the ticket could be answered, a reply was drafted, and it lacks a fact listed in the label.
- **Missed handoff:** the ticket needed a person, but a reply was drafted. A reviewer would still see it.
- **Citation accuracy:** cited sources that the label accepts, out of all cited sources.
- **Right outcome:** no wrong answer, missed handoff or unneeded handoff.

Limits of this test:

- One author, Claude Code, wrote the tickets, the labels, the prompts and the baseline. The test split was frozen
  before any tuning, but it is not independent evidence, and real tickets will be harder.
- The set is small, so a difference of a few tickets may be chance.
- A perfect score here means the test was too easy to show the agent's limits, not that the agent makes no mistakes.
- The prompts were edited once more after the development sample below, so that table describes the version before the
  final one. The version used for the test is commit `75dc6ea`, made before either system ran on the test set.
- Facts are checked with text patterns. They can miss a correct answer in unusual words, and they do not catch an
  extra false sentence.
- Delay depends on the network, the computer and the model service.
- Cost is token use times the published list price, not a figure from an invoice.

Claude Code also read every test draft against its sources. None contradicts a source, but at least three have
flaws that the automatic grading missed. They still count as right in the tables:

- **T-099** says the files are in Germany, while the article only says Frankfurt.
- **T-044** quotes the monthly Business price to a customer on annual billing without mentioning the annual discount.
- **T-076** says "If yours is a Business workspace" about hourly backups. The customer is on Team, but the agent did
  not look up the account, so the reply does not say that they would need to upgrade. This was found in a
  separate review with Claude.

### Reproduce the numbers

Run these in `backend/`, after the setup below. Paid runs need a key and stop at the spend cap.

| Numbers | Command |
|---|---|
| All result tables, from the saved replies | `python -m evals.report` |
| Baseline runs | `python -m evals.run_eval --system baseline --split dev` and `--split test --final` |
| Agent runs (paid) | `python -m evals.run_eval --system agent --workers 2` with `--split dev --limit 30 --offset 1` or `--split test --final` |
| Cost estimate before a paid run | `python -m evals.estimate` |
| Baseline threshold | `python -m evals.tune_baseline` |
| Size and split of the data, and the frozen hash | `python ../scripts/build_dataset.py` |

The test split runs once per system: the script refuses when a result file exists. Every saved reply is in
[backend/evals/results](backend/evals/results), and CI fails if the tables above differ from those files.

## How it works

```mermaid
flowchart LR
  T[Ticket] --> C[Classify<br/>model]
  C --> K[Search articles<br/>ChromaDB]
  K --> A[Look up account<br/>read-only SQL]
  A --> D[Draft with sources<br/>model]
  D --> X[Check draft<br/>fixed rules]
  X -->|problem, once| D
  X --> R[Reviewer approves,<br/>edits or rejects]
  R -->|approved| S[Send and change account]
  C & K & A & D & X -->|unsure, risky or failed| H[Person]
```

| Part | Technology | Where |
|---|---|---|
| Agent graph, prompts and draft checks | LangGraph, Claude API | [agent.py](backend/app/agent.py) |
| Article search | ChromaDB with a local embedding model | [kb.py](backend/app/kb.py) |
| Tickets, traces, approvals | PostgreSQL | [schema.sql](backend/app/schema.sql) |
| API and approval workflow | FastAPI | [main.py](backend/app/main.py), [service.py](backend/app/service.py) |
| Ticket and monitoring pages | React, TypeScript | [frontend/src](frontend/src) |

The monitoring page shows every run and step with its input, output, delay, tokens, cost and any failure.

![Monitoring page: totals, the steps of one run, and delay, calls, failures and cost by step](docs/monitoring.png)

*The monitoring page. Demo with the fake model and synthetic data, so its delays and costs are not test results.*

### Safety

| Risk | What stops it |
|---|---|
| Sending or changing something without approval | The agent only receives a model, a search function and a read-only reader. Database rows for sent replies and account changes require an approval row. |
| Seeing another customer's data | The account comes from the session, never from the ticket or the model. The agent's database login has row-level security and can read only that account. |
| Prompt injection in a ticket | Ticket text is passed as JSON data. The model and a pattern check both flag manipulation, and flagged tickets go to a person. |
| Invented sources, links or claims | Fixed rules check each draft. A bad draft is rewritten once, then handed off. |
| Tool failure or timeout | Each step has a time limit. A failure is recorded and the ticket goes to a person. |
| Runaway cost | Every paid call is logged and refused if it could take the total past $2.50. `.env` can lower that limit but not raise it. |

Tests for these cases are in [backend/tests](backend/tests). They use scripted models, so they show that the
safeguards work when the model fails, not how often a real model is fooled.

## Run it

You need Docker. The default is a fake model: no key and no cost.

```bash
docker compose up --build --wait
```

Open <http://127.0.0.1:18080>. To use a real model, copy `.env.example` to `.env`, set `LLM_PROVIDER=anthropic` and
`ANTHROPIC_API_KEY`, and run the command again. Git ignores `.env`. Run either the app or an eval with a paid model,
not both at once, because each process checks the spend cap on its own.

### Tests

```bash
docker compose up -d db
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r backend/requirements-dev.txt
cd backend && ruff check . && python -m pytest
```

Browser tests need a fresh database (`docker compose down -v` deletes the demo data) and the fake model:

```bash
docker compose up --build --wait
cd frontend && npm ci && npx playwright install chromium && npm run test:e2e
```

[CI](.github/workflows/ci.yml) runs all of this with the fake model and has no API key.

## Not included

There is no login, so the app listens on 127.0.0.1 only and the ticket form lets you choose which customer you are.
A real product would take the customer from its own sign-in and record reviewers from staff accounts.

## License

[MIT](LICENSE), copyright 2026 Daniel Chen.
