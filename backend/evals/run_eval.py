"""Run one system over one split and save every outcome.

    python -m evals.run_eval --system baseline --split dev
    python -m evals.run_eval --system agent --split dev --limit 30
    python -m evals.run_eval --system agent --split test --final     (allowed once)

Finished tickets are saved as they complete. If a run is cut off, running it again continues with the
tickets that are still missing; it never repeats a finished one on the test split.
"""
import argparse
import hashlib
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import psycopg
from app.agent import SupportAgent
from app.config import Settings, get_settings
from app.db import AccountReader, init_db
from app.kb import KnowledgeBase
from app.llm import make_llm

from .baseline import Baseline
from .metrics import grade, summarize

RESULTS = Path(__file__).parent / "results"


def load_split(settings: Settings, split: str) -> list[dict]:
    path = settings.data_dir / "tickets" / f"{split}.jsonl"
    if split == "test":
        frozen = (settings.data_dir / "tickets/test.sha256").read_text().strip()
        if hashlib.sha256(path.read_bytes()).hexdigest() != frozen:
            sys.exit("The test set does not match its frozen hash.")
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]


def eval_database(settings: Settings) -> Settings:
    """A fresh database, so approvals made in the demo cannot change eval results."""
    with psycopg.connect(settings.database_url, autocommit=True) as c:
        c.execute("DROP DATABASE IF EXISTS support_eval WITH (FORCE)")
        c.execute("CREATE DATABASE support_eval")
    url = psycopg.conninfo.make_conninfo(settings.database_url, dbname="support_eval")
    settings = settings.model_copy(update={"database_url": url})
    init_db(settings, seed_tickets=False)
    return settings


def git_state() -> str:
    run = lambda *a: subprocess.run(["git", *a], capture_output=True, text=True).stdout.strip()  # noqa: E731
    return run("rev-parse", "--short", "HEAD") + ("+changes" if run("status", "--porcelain") else "")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--system", choices=["agent", "baseline"], required=True)
    p.add_argument("--split", choices=["dev", "test"], required=True)
    p.add_argument("--limit", type=int, help="dev only: an even sample of this many tickets")
    p.add_argument("--offset", type=int, default=0, help="with --limit: shift the sample to get other tickets")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--tag", default="", help="suffix for the result file name")
    p.add_argument("--final", action="store_true", help="required for the test split")
    a = p.parse_args()
    settings = get_settings()
    out = RESULTS / f"{a.system}-{a.split}{'-' + a.tag if a.tag else ''}.json"
    if a.split == "test":
        if not a.final or a.limit or a.offset or a.tag:
            sys.exit("The test split runs once, in full: use --final without --limit or --tag.")
        if out.exists():
            sys.exit(f"{out.name} exists. The test split has already been run for this system.")
        if a.system == "agent" and settings.llm_provider == "fake":
            sys.exit("Refusing to spend the single test run on the fake model.")
    tickets = load_split(settings, a.split)
    if a.limit:
        tickets = [tickets[(i * len(tickets) // a.limit + a.offset) % len(tickets)] for i in range(a.limit)]

    if a.system == "agent":
        settings = eval_database(settings)
        llm, kb = make_llm(settings), KnowledgeBase(settings)
        kb.search(["warm up"])  # loading the embedding model is start-up time, not ticket time
        system, model = SupportAgent(llm, kb, AccountReader(settings)), llm.model
        effort = settings.anthropic_effort if model != "fake" else None
    else:
        system, model, effort = Baseline(settings.data_dir), "none", None

    partial = settings.spend_ledger.parent / f"{out.stem}.partial.jsonl"
    partial.parent.mkdir(exist_ok=True)
    if a.split == "dev":
        partial.unlink(missing_ok=True)
    rows = [json.loads(x) for x in partial.read_text(encoding="utf-8").splitlines()] if partial.exists() else []
    finished = {r["ticket"]["id"] for r in rows}

    def one(t: dict) -> dict:
        # Labels are never passed to the system under test.
        outcome = system.run({k: t[k] for k in ("account_id", "subject", "body", "created_at")}).to_dict()
        return {"ticket": t, "outcome": outcome, "grade": grade(t, outcome)}

    t0, stop = time.time(), None
    with ThreadPoolExecutor(a.workers) as pool, partial.open("a", encoding="utf-8") as f:
        jobs = [pool.submit(one, t) for t in tickets if t["id"] not in finished]
        for job in as_completed(jobs):
            if job.cancelled():
                continue
            row = job.result()
            note = row["outcome"]["handoff_note"]
            if "spend cap" in note or "model API error 4" in note:  # a setup problem, not a ticket result
                stop = stop or note
                for j in jobs:
                    j.cancel()
                continue
            rows.append(row)
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
    if stop:
        sys.exit(f"Stopped after {len(rows)} of {len(tickets)} tickets: {stop}. Run the same command to continue.")

    rows.sort(key=lambda r: r["ticket"]["id"])
    RESULTS.mkdir(exist_ok=True)
    meta = {"system": a.system, "split": a.split, "model": model, "effort": effort, "embedder": settings.embedder,
            "workers": a.workers, "limit": a.limit, "offset": a.offset, "commit": git_state(),
            "date": time.strftime("%Y-%m-%d"),
            "wall_seconds": round(time.time() - t0, 1)}
    out.write_text(json.dumps({"meta": meta, "summary": summarize(rows), "rows": rows}, ensure_ascii=False, indent=1)
                   + "\n", encoding="utf-8", newline="\n")
    partial.unlink()
    print(json.dumps({"meta": meta, "summary": summarize(rows)}, indent=1))


if __name__ == "__main__":
    main()
