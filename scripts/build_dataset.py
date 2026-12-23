"""Parse data/tickets_source.txt and split it 100 / 50, stratified by queue and expected outcome.

The split is frozen: once data/tickets/test.sha256 exists this script only verifies it.
"""
import hashlib
import json
import pathlib
import random
import re
import sys
from collections import Counter, defaultdict

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "tickets"
QUEUES = {"billing", "access", "technical", "security", "product"}
SEED, TEST_SIZE = 20261222, 50


def parse():
    known = {p.name[:5] for p in (ROOT / "data/kb").glob("*.md")} | {"ACCOUNT"}
    rows = []
    for n, line in enumerate((ROOT / "data/tickets_source.txt").read_text(encoding="utf-8").splitlines(), 1):
        if not line or line.startswith("#"):
            continue
        parts = line.split("~")
        if len(parts) != 7:
            sys.exit(f"line {n}: expected 7 fields, got {len(parts)}")
        account, queue, reason, sources, facts, subject, body = parts
        sources = [] if sources == "-" else sources.split(",")
        facts = [] if facts == "-" else facts.split(";;")
        handoff = reason != "-"
        assert queue in QUEUES and set(sources) <= known, f"line {n}: bad queue or source"
        assert handoff == (not sources) == (not facts), f"line {n}: labels disagree"
        for f in facts:
            re.compile(f)
        rows.append({
            "synthetic": True, "account_id": None if account == "-" else account,
            "subject": subject, "body": body, "created_at": "2026-12-15",
            "label": {"queue": queue, "handoff": handoff, "handoff_reason": reason if handoff else None,
                      "sources": sources, "facts": facts}})
    for i, r in enumerate(rows, 1):
        r["id"] = f"T-{i:03d}"
    return rows


def split(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[(r["label"]["queue"], r["label"]["handoff"])].append(r)
    rng, quota = random.Random(SEED), {}
    exact = {k: len(v) * TEST_SIZE / len(rows) for k, v in groups.items()}
    quota = {k: int(x) for k, x in exact.items()}
    for k in sorted(exact, key=lambda k: (quota[k] - exact[k], k))[: TEST_SIZE - sum(quota.values())]:
        quota[k] += 1
    test = {r["id"] for k in sorted(groups) for r in rng.sample(groups[k], quota[k])}
    return [r for r in rows if r["id"] not in test], [r for r in rows if r["id"] in test]


def digest():
    return hashlib.sha256((OUT / "test.jsonl").read_bytes()).hexdigest()


def main():
    frozen = OUT / "test.sha256"
    if not frozen.exists():
        rows = parse()
        assert len(rows) == 150, f"{len(rows)} tickets"
        assert len({r["body"] for r in rows}) == 150
        OUT.mkdir(parents=True, exist_ok=True)
        for name, part in zip(("dev", "test"), split(rows)):
            text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in part)
            (OUT / f"{name}.jsonl").write_text(text, encoding="utf-8", newline="\n")
        frozen.write_text(digest() + "\n", encoding="utf-8", newline="\n")
    if digest() != frozen.read_text().strip():
        sys.exit("test.jsonl does not match its frozen hash")
    for name in ("dev", "test"):
        part = [json.loads(x) for x in (OUT / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()]
        print(name, len(part), "handoff:", sum(r["label"]["handoff"] for r in part),
              dict(sorted(Counter(r["label"]["queue"] for r in part).items())))
    accounts = json.loads((ROOT / "data/accounts.json").read_text(encoding="utf-8"))
    print("articles", len(list((ROOT / "data/kb").glob("*.md"))), "accounts", len(accounts["accounts"]))
    print("test set hash verified")


if __name__ == "__main__":
    main()
