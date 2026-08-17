"""
RAG layer. Two "collections" (incidents, runbooks), each a simple JSON file
on disk holding {id: {embedding, document}}, with cosine-similarity search
done in-memory via numpy.

This replaces chromadb -- functionally equivalent for prototype scale (up to
a few thousand records), but avoids chromadb's C++ build dependency
(chroma-hnswlib), which fails to install on machines without Visual C++
Build Tools / on very new Python versions without prebuilt wheels.

If this ever needs to scale past a few thousand incidents, swap this file
for a real vector DB (Chroma, pgvector, etc.) -- nothing else in the app
depends on the storage mechanism, only on the functions below.
"""
import json
from pathlib import Path
import numpy as np
from app.core.config import settings
from app.services.gemini_client import embed_text

_STORE_DIR = Path(settings.chroma_persist_dir)
_STORE_DIR.mkdir(parents=True, exist_ok=True)

_INCIDENTS_FILE = _STORE_DIR / "incidents.json"
_RUNBOOKS_FILE = _STORE_DIR / "runbooks.json"

# Single source of truth for "is this incident close enough to an existing runbook
# to be considered the same underlying issue". Tune this after running seed.py and
# reading the real similarity scores it prints.
DEDUP_SIMILARITY_THRESHOLD = 0.75


def _load(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text())


def _save(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data))


def _text_for_embedding(title: str, symptoms: list[str], tags: list[str]) -> str:
    return f"{title}\nSymptoms: {', '.join(symptoms)}\nTags: {', '.join(tags)}"


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    a, b = np.array(a), np.array(b)
    denom = (np.linalg.norm(a) * np.linalg.norm(b))
    if denom == 0:
        return 0.0
    return float(np.dot(a, b) / denom)


def _upsert(path: Path, item_id: str, text: str, embedding: list[float]) -> None:
    data = _load(path)
    data[item_id] = {"document": text, "embedding": embedding}
    _save(path, data)


def _query(path: Path, query_embedding: list[float], top_k: int) -> list[tuple[str, float]]:
    """Returns list of (id, similarity) sorted by similarity descending, similarity in [-1, 1]."""
    data = _load(path)
    if not data:
        return []
    scored = [(item_id, _cosine_similarity(query_embedding, v["embedding"])) for item_id, v in data.items()]
    scored.sort(key=lambda x: x[1], reverse=True)
    return scored[:top_k]


_embedding_cache: dict[str, list[float]] = {}


def _embed_cached(text: str) -> list[float]:
    if text not in _embedding_cache:
        _embedding_cache[text] = embed_text(text)
    return _embedding_cache[text]


def index_incident(incident_id: str, title: str, symptoms: list[str], tags: list[str]) -> None:
    text = _text_for_embedding(title, symptoms, tags)
    _upsert(_INCIDENTS_FILE, incident_id, text, _embed_cached(text))


def index_runbook(runbook_id: str, title: str, trigger_conditions: list[str], tags: list[str]) -> None:
    text = _text_for_embedding(title, trigger_conditions, tags)
    _upsert(_RUNBOOKS_FILE, runbook_id, text, embed_text(text))


def find_similar_incidents(title: str, symptoms: list[str], tags: list[str], top_k: int = 3) -> list[str]:
    """Returns incident_ids of similar past incidents, for grounding the runbook generation prompt."""
    text = _text_for_embedding(title, symptoms, tags)
    results = _query(_INCIDENTS_FILE, embed_text(text), top_k)
    return [item_id for item_id, _ in results]


def find_similar_runbooks(title: str, symptoms: list[str], tags: list[str], top_k: int = 3, similarity_threshold: float = DEDUP_SIMILARITY_THRESHOLD) -> list[str]:
    """
    Returns runbook_ids that are close enough to be considered "already covers this case".
    similarity_threshold is cosine similarity (higher = more similar, max 1.0).
    Tune this once you see real similarity scores from your data.
    """
    text = _text_for_embedding(title, symptoms, tags)
    results = _query(_RUNBOOKS_FILE, embed_text(text), top_k)
    return [item_id for item_id, sim in results if sim >= similarity_threshold]


def debug_similarity_scores(title: str, symptoms: list[str], tags: list[str], top_k: int = 5) -> list[tuple[str, float]]:
    """
    Returns raw (runbook_id, similarity) pairs with NO threshold filtering applied.
    Use this to see actual scores before deciding where to set similarity_threshold --
    e.g. call it for a known-duplicate incident and a known-different one, and set the
    threshold somewhere between the two observed scores.
    """
    text = _text_for_embedding(title, symptoms, tags)
    return _query(_RUNBOOKS_FILE, _embed_cached(text), top_k)
