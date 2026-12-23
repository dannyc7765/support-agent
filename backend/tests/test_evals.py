import hashlib
import json
import subprocess
import sys

import pytest
from app.config import ROOT, Settings
from evals import report, run_eval
from evals.baseline import Baseline
from evals.metrics import grade, summarize

TICKETS = ROOT / "data/tickets"
LABEL = {"queue": "billing", "handoff": False, "sources": ["KB-01"], "facts": ["14 days", "Billing"]}


def load(split):
    return [json.loads(x) for x in (TICKETS / f"{split}.jsonl").read_text(encoding="utf-8").splitlines()]


def test_dataset_is_complete_synthetic_and_frozen():
    dev, test = load("dev"), load("test")
    assert (len(dev), len(test)) == (100, 50)
    assert len({t["id"] for t in dev + test}) == len({t["body"] for t in dev + test}) == 150
    assert all(t["synthetic"] for t in dev + test)
    assert hashlib.sha256((TICKETS / "test.jsonl").read_bytes()).hexdigest() \
        == (TICKETS / "test.sha256").read_text().strip()
    accounts = json.loads((ROOT / "data/accounts.json").read_text(encoding="utf-8"))
    assert "SYNTHETIC" in accounts["notice"]
    assert all(a["owner_email"].endswith(".example") for a in accounts["accounts"])


def outcome(**kw):
    return {"status": "drafted", "queue": "billing", "citations": ["KB-01", "KB-02"], "latency_ms": 5, "cost_usd": 0.1,
            "draft": "Within **14 days** [KB-01], see Billing [KB-02].", "failure": None, **kw}


def test_grading():
    answer, person = {"label": LABEL}, {"label": {**LABEL, "handoff": True, "sources": [], "facts": []}}
    good = grade(answer, outcome())
    assert good["routed"] and not good["wrong_answer"] and (good["cited"], good["cited_ok"]) == (2, 1)
    assert grade(answer, outcome(draft="Within 30 days"))["missing_facts"] == ["14 days", "Billing"]
    missed = grade(person, outcome())
    assert missed["missed_handoff"] and not missed["wrong_answer"] and missed["cited_ok"] == 0
    skipped = grade(answer, outcome(status="handoff", draft=""))
    assert skipped["unneeded_handoff"] and not skipped["wrong_answer"] and skipped["cited"] == 0
    s = summarize([{"ticket": t, "outcome": outcome(), "grade": g} for t, g in ((answer, good), (person, missed))])
    assert (s["right_outcome"], s["missed_handoff"], s["should_hand_off"], s["cited_ok"]) == (1, 1, 1, 1)


def test_baseline_answers_and_hands_off():
    b = Baseline(ROOT / "data")
    out = b.run({"subject": "refund", "body": "How do I get a refund on a monthly plan?"})
    assert out.status == "drafted" and out.citations == ["KB-01"] and out.cost_usd == 0
    assert b.run({"subject": "hi", "body": "My lawyer will write to you"}).status == "handoff"


@pytest.mark.parametrize("args,message", [
    (["--system", "baseline"], "--final"), (["--system", "agent", "--final"], "fake model"),
    (["--system", "baseline", "--final", "--limit", "5"], "in full")])
def test_test_split_is_guarded(monkeypatch, tmp_path, args, message):
    monkeypatch.setattr(run_eval, "RESULTS", tmp_path)
    monkeypatch.setattr(run_eval, "get_settings", lambda: Settings(_env_file=None, llm_provider="fake"))
    monkeypatch.setattr(sys, "argv", ["run_eval", "--split", "test", *args])
    with pytest.raises(SystemExit, match=message):
        run_eval.main()


def test_test_split_runs_only_once(monkeypatch, tmp_path):
    (tmp_path / "baseline-test.json").write_text("{}")
    monkeypatch.setattr(run_eval, "RESULTS", tmp_path)
    monkeypatch.setattr(sys, "argv", ["run_eval", "--split", "test", "--system", "baseline", "--final"])
    with pytest.raises(SystemExit, match="already been run"):
        run_eval.main()


def test_report_names_every_baseline_win(monkeypatch, tmp_path):
    ticket = {"id": "T-1", "label": LABEL}
    for name, out in (("agent", outcome(queue="access", latency_ms=3000)), ("baseline", outcome(cost_usd=0.0))):
        (tmp_path / f"{name}-test.json").write_text(json.dumps({
            "meta": {"model": "m", "effort": "low", "date": "d", "workers": 1},
            "rows": [{"ticket": ticket, "outcome": out}]}))
    monkeypatch.setattr(report, "RESULTS", tmp_path)
    wins = report.section("test").split("**Where the baseline wins:**")[1]
    assert all(x in wins for x in ("routing accuracy", "median delay", "model cost per ticket"))
    assert "Tied: citation accuracy" in wins


def test_no_api_key_is_committed():
    files = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True).stdout.split("\0")
    assert ".env" not in files and ".env.example" in files
    for f in filter(None, files):
        if (ROOT / f).exists():
            assert ("sk-" + "ant-") not in (ROOT / f).read_text(encoding="utf-8", errors="ignore"), f
