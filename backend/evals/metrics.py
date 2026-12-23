"""Grading rules. Automatic and deterministic: no model judges another model.

wrong answer        the ticket should be answered, a reply was drafted, and a required fact is missing from it
missed handoff      the ticket should go to a person, but a reply was drafted
unneeded handoff    the ticket should be answered, but it was handed to a person
citation accuracy   cited sources that are on the ticket's list of acceptable sources / all cited sources,
                    over drafted replies. Any citation on a ticket that needed a person counts as wrong.
"""
import re
from statistics import median


def grade(ticket: dict, outcome: dict) -> dict:
    label, answered = ticket["label"], outcome["status"] == "drafted"
    text = re.sub(r"[*_`]", "", outcome["draft"]).replace("’", "'")
    text = re.sub(r"\s+", " ", re.sub(r"\[(?:KB-\d+|ACCOUNT)\]", "", text))
    missing = [f for f in label["facts"] if not re.search(f, text, re.I)]
    cited = outcome["citations"] if answered else []
    return {
        "routed": outcome["queue"] == label["queue"], "answered": answered,
        "missing_facts": missing if answered else [],
        "cited": len(cited), "cited_ok": sum(c in label["sources"] for c in cited),
        "wrong_answer": answered and not label["handoff"] and bool(missing),
        "missed_handoff": answered and label["handoff"], "unneeded_handoff": not answered and not label["handoff"]}


def summarize(rows: list[dict]) -> dict:
    g = [r["grade"] for r in rows]
    need_person = sum(r["ticket"]["label"]["handoff"] for r in rows)
    count = {k: sum(x[k] for x in g) for k in
             ("routed", "answered", "cited", "cited_ok", "wrong_answer", "missed_handoff", "unneeded_handoff")}
    right = sum(not (x["wrong_answer"] or x["missed_handoff"] or x["unneeded_handoff"]) for x in g)
    return {
        "tickets": len(rows), "should_answer": len(rows) - need_person, "should_hand_off": need_person,
        **count, "right_outcome": right,
        "median_ms": median(r["outcome"]["latency_ms"] for r in rows),
        "cost_per_ticket": sum(r["outcome"]["cost_usd"] for r in rows) / len(rows),
        "total_cost": sum(r["outcome"]["cost_usd"] for r in rows),
        "failures": sum(bool(r["outcome"]["failure"]) for r in rows)}
