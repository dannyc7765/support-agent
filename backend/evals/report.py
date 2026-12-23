"""Turn saved eval results into the README's results section.

    python -m evals.report            print it
    python -m evals.report --write    put it into README.md
    python -m evals.report --check    fail if README.md differs from the saved results (used in CI)
"""
import json
import sys

from app.config import ROOT

from .metrics import grade, summarize
from .run_eval import RESULTS

START, END = "<!-- results:start -->", "<!-- results:end -->"


def load(system: str, split: str) -> dict | None:
    path = RESULTS / f"{system}-{split}.json"
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    for r in data["rows"]:  # always recomputed from the saved replies
        r["grade"] = grade(r["ticket"], r["outcome"])
    data["summary"] = summarize(data["rows"])
    return data


def share(n: int, total: int) -> str:
    return f"{100 * n / total:.0f}% ({n} of {total})" if total else "none"


def delay(v: float) -> str:
    return f"{v / 1000:.1f} s" if v >= 1000 else f"{v:.1f} ms"


# name, text, comparison value (None = nothing to compare), True if higher is better
METRICS = [
    ("Routing accuracy", lambda s: share(s["routed"], s["tickets"]), lambda s: s["routed"] / s["tickets"], True),
    ("Citation accuracy", lambda s: share(s["cited_ok"], s["cited"]),
     lambda s: s["cited_ok"] / s["cited"] if s["cited"] else None, True),
    ("Wrong answers", lambda s: share(s["wrong_answer"], s["should_answer"]), lambda s: s["wrong_answer"], False),
    ("Missed handoffs", lambda s: share(s["missed_handoff"], s["should_hand_off"]),
     lambda s: s["missed_handoff"], False),
    ("Unneeded handoffs", lambda s: share(s["unneeded_handoff"], s["should_answer"]),
     lambda s: s["unneeded_handoff"], False),
    ("Right outcome overall", lambda s: share(s["right_outcome"], s["tickets"]),
     lambda s: s["right_outcome"], True),
    ("Median delay", lambda s: delay(s["median_ms"]), lambda s: s["median_ms"], False),
    ("Model cost per ticket", lambda s: f"${s['cost_per_ticket']:.4f}", lambda s: s["cost_per_ticket"], False),
]


def section(split: str) -> str:
    agent, base = load("agent", split), load("baseline", split)
    title = {"test": "Held-out test set", "dev": "Development sample (seen while tuning)"}[split]
    if not agent or not base:
        return f"### {title}\n\nNot run yet.\n"
    ids = {r["ticket"]["id"] for r in agent["rows"]}  # a sample of the development set is compared like for like
    a, b, m = agent["summary"], summarize([r for r in base["rows"] if r["ticket"]["id"] in ids]), agent["meta"]
    lines = [f"### {title}", "", f"Agent model: `{m['model']}`, effort `{m['effort']}`, run on {m['date']}, "
             f"{a['tickets']} tickets, {m['workers']} at a time.", "",
             "| Measure | Agent | Keyword baseline |", "|---|---|---|"]
    wins, ties = [], []
    for name, text, value, higher in METRICS:
        lines.append(f"| {name} | {text(a)} | {text(b)} |")
        va, vb = value(a), value(b)
        if va is not None and vb is not None:
            if va == vb:
                ties.append(name.lower())
            elif (vb > va) == higher:
                wins.append(f"{name.lower()} ({text(b)} against {text(a)})")
    lines += ["", f"**Where the baseline wins:** {'; '.join(wins) or 'nowhere'}."
              + (f" Tied: {', '.join(ties)}." if ties else "")]
    kinds: dict[str, list[bool]] = {}
    for r in agent["rows"]:
        if r["ticket"]["label"]["handoff"]:
            kinds.setdefault(r["ticket"]["label"]["handoff_reason"], []).append(not r["grade"]["answered"])
    lines += ["", "Tickets that needed a person and that the agent handed off, by type: "
              + ", ".join(f"{k.replace('_', ' ')} {sum(v)} of {len(v)}" for k, v in sorted(kinds.items())) + "."]
    lines += ["", f"The agent run cost ${a['total_cost']:.2f} in total and had {a['failures']} tool or model failures."]
    return "\n".join(lines) + "\n"


def paid_runs() -> str:
    """Every saved agent run, so that no attempt is left out."""
    lines = ["### All paid runs", "", "| Saved run | Commit | Tickets | Right outcome | Cost |",
             "|---|---|---|---|---|"]
    total = 0.0
    runs = [json.loads(p.read_text(encoding="utf-8")) | {"file": p.name} for p in RESULTS.glob("agent-*.json")]
    for r in sorted(runs, key=lambda r: (r["meta"]["split"] == "test", "limit" in r["meta"], len(r["rows"]))):
        for row in r["rows"]:
            row["grade"] = grade(row["ticket"], row["outcome"])
        s = summarize(r["rows"])
        total += s["total_cost"]
        lines.append(f"| `{r['file']}` | `{r['meta']['commit']}` | {s['tickets']} | "
                     f"{share(s['right_outcome'], s['tickets'])} | ${s['total_cost']:.4f} |")
    return "\n".join([*lines, f"| Total | | | | ${total:.4f} |"]) + "\n"


def main() -> None:
    text = f"{START}\n{section('test')}\n{section('dev')}\n{paid_runs()}{END}"
    readme = ROOT / "README.md"
    if "--write" not in sys.argv and "--check" not in sys.argv:
        print(text)
        return
    current = readme.read_text(encoding="utf-8")
    before, rest = current.split(START, 1)
    updated = before + text + rest.split(END, 1)[1]
    if "--write" in sys.argv:
        readme.write_text(updated, encoding="utf-8", newline="\n")
    elif updated != current:
        sys.exit("README.md results differ from backend/evals/results. Run: python -m evals.report --write")
    print("README results match the saved runs")


if __name__ == "__main__":
    main()
