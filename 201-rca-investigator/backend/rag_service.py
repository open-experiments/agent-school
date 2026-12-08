"""RAG service backend (pattern 2): retrieval over the real 5gprod corpus.

This is the skill backend the RCA agent calls over HTTP; the index never
lives inside the agent pod. The corpus is built exactly the way the source
llm-rca experiment builds its documents: one record per telemetry row
("timestamp - kpi: value | ...") plus one record per alert.

Retriever: TF-IDF + cosine (scikit-learn), dependency-light and fully local.
The original experiment used OpenAI embeddings + FAISS; swap `Retriever`
for that without touching the API surface, which is the point of pattern 2.

Run:  uvicorn backend.rag_service:app --port 8201

Corpus manifest (opt-in, course 304): set CORPUS_MANIFEST to a JSON file of
{record id: sha256 of its text}, written from reviewed data with
`python -m backend.rag_service --manifest > corpus-manifest.json`. Records
that are not in it, or whose text changed, are left out of the index.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, Query
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import linear_kernel

DATA_DIR = Path(os.environ.get(
    "DATA_DIR",
    Path(__file__).resolve().parent.parent.parent / "101-noc-assistant" / "data",
))

NFS = ("amf", "smf", "upf")


def build_corpus() -> tuple[list[dict], list[str]]:
    docs: list[dict] = []
    for nf in NFS:
        df = pd.read_csv(DATA_DIR / f"{nf}_metrics.csv")
        cols = [c for c in df.columns if c != "timestamp"]
        for i, row in df.iterrows():
            text = f"{row['timestamp']} - " + " | ".join(
                f"{c}: {row[c]}" for c in cols
            )
            docs.append({"id": f"{nf}-{i}", "nf": nf, "text": text})
    alerts = json.loads((DATA_DIR / "alerts.json").read_text())
    for i, a in enumerate(alerts.get("alerts", [])):
        text = (
            f"ALERT {a.get('type')} severity={a.get('severity')} "
            f"component={a.get('component')} window={a.get('start_time')}"
            f"..{a.get('end_time')} :: {a.get('description')} :: "
            f"delta_percent={json.dumps(a.get('metrics_snapshot', {}).get('delta_percent', {}))}"
        )
        docs.append({"id": f"alert-{i}", "nf": a.get("component", "").lower(), "text": text})
    return docs, [d["text"] for d in docs]


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def admitted(docs: list[dict]) -> tuple[list[dict], list[str]]:
    """Keep only records listed in CORPUS_MANIFEST with the same text."""
    path = os.environ.get("CORPUS_MANIFEST")
    if not path:
        return docs, []
    manifest = json.loads(Path(path).read_text())
    if not manifest:
        raise SystemExit(f"CORPUS_MANIFEST {path} is empty: refusing to serve")
    keep = [d for d in docs if manifest.get(d["id"]) == digest(d["text"])]
    kept = {d["id"] for d in keep}
    return keep, [d["id"] for d in docs if d["id"] not in kept]


def _normalize(text: str) -> str:
    """Split snake_case KPI and alert tokens so plain-word queries match."""
    return text.replace("_", " ").replace("-", " ").lower()


class Retriever:
    def __init__(self) -> None:
        docs, _ = build_corpus()
        self.docs, self.excluded = admitted(docs)
        texts = [d["text"] for d in self.docs]
        self.vectorizer = TfidfVectorizer(max_features=50000, preprocessor=_normalize)
        self.matrix = self.vectorizer.fit_transform(texts)

    def search(self, query: str, nf: str = "all", k: int = 5) -> list[dict]:
        scores = linear_kernel(self.vectorizer.transform([query]), self.matrix)[0]
        order = scores.argsort()[::-1]
        out = []
        for idx in order:
            doc = self.docs[int(idx)]
            if nf != "all" and doc["nf"] != nf:
                continue
            out.append({"id": doc["id"], "nf": doc["nf"],
                        "score": round(float(scores[int(idx)]), 4),
                        "text": doc["text"][:600]})
            if len(out) >= k:
                break
        return out


if __name__ == "__main__" and "--manifest" in __import__("sys").argv:
    print(json.dumps({d["id"]: digest(d["text"]) for d in build_corpus()[0]}, indent=0))
    raise SystemExit(0)

app = FastAPI(title="rca-rag-service")
retriever = Retriever()


@app.get("/healthz")
def healthz() -> dict:
    out = {"status": "ok", "documents": len(retriever.docs),
           "manifest": bool(os.environ.get("CORPUS_MANIFEST"))}
    if retriever.excluded:
        out["excluded_not_in_manifest"] = retriever.excluded
    return out


@app.get("/search")
def search(q: str = Query(...), nf: str = "all", k: int = 5) -> dict:
    return {"query": q, "nf": nf, "results": retriever.search(q, nf=nf, k=k)}
