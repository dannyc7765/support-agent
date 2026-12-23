"""The comparison system: keyword rules for routing and handoff, BM25 search, best section pasted as the reply."""
import math
import re
import time
from collections import Counter

from app.agent import Outcome
from app.kb import load_sections, tokenize
from app.keywords import HANDOFF_WORDS, route

STOP = set("a an and are as at be but by can do does for from get have how i if in is it me my no not of on or our "
           "so that the there they this to up was we what when where which who will with you your".split())


class Baseline:
    def __init__(self, data_dir, threshold: float = 8.0):
        self.threshold = threshold
        self.sections = load_sections(data_dir)
        self.docs = [Counter(self.words(f"{s.title} {s.title} {s.heading} {s.heading} {s.text}"))
                     for s in self.sections]
        self.avg = sum(sum(d.values()) for d in self.docs) / len(self.docs)
        self.df = Counter(w for d in self.docs for w in d)

    @staticmethod
    def words(text: str) -> list[str]:
        return [w for w in tokenize(text) if w not in STOP]

    def score(self, query: list[str], doc: Counter) -> float:
        n, size, total = len(self.docs), sum(doc.values()), 0.0
        for w in set(query):
            if tf := doc[w]:
                idf = math.log(1 + (n - self.df[w] + 0.5) / (self.df[w] + 0.5))
                total += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * size / self.avg))
        return total

    def run(self, ticket: dict) -> Outcome:
        t0 = time.perf_counter()
        text = f"{ticket['subject']} {ticket['body']}"
        query = self.words(text)
        best, section = max(((self.score(query, d), s) for d, s in zip(self.docs, self.sections)), key=lambda x: x[0])
        out = Outcome(queue=route(text))
        if re.search(HANDOFF_WORDS, text, re.I):
            out.handoff_reason = "keyword"
        elif best < self.threshold:
            out.handoff_reason = "low_score"
        else:
            out.status, out.citations = "drafted", [section.doc_id]
            out.draft = f"{section.text} [{section.doc_id}]"
        out.latency_ms = (time.perf_counter() - t0) * 1000
        return out
