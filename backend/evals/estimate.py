"""Estimate the price of a paid run without calling the API.

Builds the real prompts for the development tickets and assumes a token count per character and an answer length.
"""
import json

from app.agent import SupportAgent
from app.config import get_settings
from app.kb import KnowledgeBase
from app.llm import PRICES, FakeLLM

from .run_eval import load_split

CHARS_PER_TOKEN = (4.0, 2.8)        # low, high estimate
OUTPUT_TOKENS = {"classify": (150, 500), "draft": (300, 1000)}  # includes thinking tokens


class Recorder(FakeLLM):
    def __init__(self):
        self.calls = []

    def complete(self, task, system, user, schema):
        self.calls.append((task, len(system) + len(user) + len(json.dumps(schema))))
        return super().complete(task, system, user, schema)


class Accounts:
    def lookup(self, account_id, names):
        return {"overview": [{"id": account_id, "padding": "x" * 350}], "invoices": []}


def main():
    s = get_settings()
    tickets, rec = load_split(s, "dev"), Recorder()
    agent = SupportAgent(rec, KnowledgeBase(s), Accounts())
    for t in tickets:
        agent.run(t)
    print(f"{len(rec.calls)} model calls for {len(tickets)} tickets, no prompt caching assumed")
    for model, (p_in, p_out, _) in PRICES.items():
        low, high = (sum(chars / CHARS_PER_TOKEN[i] * p_in + OUTPUT_TOKENS[task][i] * p_out
                         for task, chars in rec.calls) / 1e6 / len(tickets) for i in (0, 1))
        print(f"{model:18} per ticket ${low:.4f} to ${high:.4f} | "
              + " | ".join(f"{n} tickets ${low * n:.2f} to ${high * n:.2f}" for n in (30, 50, 100, 150)))


if __name__ == "__main__":
    main()
