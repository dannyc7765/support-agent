"""Knowledge base search in ChromaDB. One entry per '## ' section."""
import hashlib
import math
import re
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass

import chromadb
from chromadb.api.types import EmbeddingFunction

from .config import Settings
from .db import ToolFailure, ToolTimeout


@dataclass(frozen=True)
class Section:
    doc_id: str
    title: str
    heading: str
    text: str


def load_sections(data_dir) -> list[Section]:
    out = []
    for path in sorted((data_dir / "kb").glob("*.md")):
        _, front, body = path.read_text(encoding="utf-8").split("---\n", 2)
        meta = dict(line.split(": ", 1) for line in front.strip().splitlines())
        for part in body.split("## ")[1:]:
            heading, text = part.split("\n", 1)
            out.append(Section(meta["id"], meta["title"], heading.strip(), text.strip()))
    return out


def tokenize(text: str) -> list[str]:
    return [t[:-1] if len(t) > 3 and t.endswith("s") else t for t in re.findall(r"[a-z0-9]+", text.lower())]


class HashEmbedding(EmbeddingFunction):
    """Small deterministic embedding for tests and CI: no model download."""

    def __init__(self):
        pass

    @staticmethod
    def name() -> str:
        return "support-hash"

    def get_config(self) -> dict:
        return {}

    @staticmethod
    def build_from_config(config):
        return HashEmbedding()

    def __call__(self, input):
        vectors = []
        for text in input:
            v = [0.0] * 512
            for t in tokenize(text):
                v[int(hashlib.md5(t.encode()).hexdigest(), 16) % 512] += 1.0
            norm = math.sqrt(sum(x * x for x in v)) or 1.0
            vectors.append([x / norm for x in v])
        return vectors


class KnowledgeBase:
    def __init__(self, settings: Settings):
        self.timeout_s = settings.kb_timeout_s
        self.sections = load_sections(settings.data_dir)
        self.executor = ThreadPoolExecutor(max_workers=8, thread_name_prefix="kb")
        client = (chromadb.HttpClient(host=settings.chroma_host, port=settings.chroma_port)
                  if settings.chroma_host else chromadb.EphemeralClient())
        if settings.embedder == "hash":
            embed = HashEmbedding()
        else:
            from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
            embed = DefaultEmbeddingFunction()
        # The name carries a content hash, so edited articles are always indexed again.
        content = "".join(f"{s.doc_id}{s.heading}{s.text}" for s in self.sections)
        name = f"kb-{settings.embedder}-{hashlib.sha256(content.encode()).hexdigest()[:12]}"
        self.collection = client.get_or_create_collection(
            name, embedding_function=embed, configuration={"hnsw": {"space": "cosine"}})
        if self.collection.count() != len(self.sections):
            self.collection.upsert(
                ids=[f"{s.doc_id}#{i}" for i, s in enumerate(self.sections)],
                documents=[f"{s.title}. {s.heading}. {s.text}" for s in self.sections],
                metadatas=[{"index": i} for i in range(len(self.sections))])

    def _query(self, queries: list[str], k: int):
        return self.collection.query(query_texts=queries, n_results=k, include=["metadatas", "distances"])

    def search(self, queries: list[str], k: int = 5) -> list[dict]:
        """Best sections over all queries, closest first."""
        future = self.executor.submit(self._query, queries, k)
        try:
            res = future.result(timeout=self.timeout_s)
        except FutureTimeout as e:
            raise ToolTimeout("knowledge base search timed out") from e
        except Exception as e:
            raise ToolFailure(f"knowledge base search failed: {type(e).__name__}") from e
        best: dict[int, float] = {}
        for metas, dists in zip(res["metadatas"], res["distances"]):
            for m, d in zip(metas, dists):
                best[m["index"]] = min(d, best.get(m["index"], 9.0))
        hits = []
        for i in sorted(best, key=best.get)[: k + 2]:
            s = self.sections[i]
            hits.append({"id": s.doc_id, "title": s.title, "heading": s.heading, "text": s.text,
                         "distance": round(best[i], 4)})
        return hits
