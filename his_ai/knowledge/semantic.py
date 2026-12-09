"""Optional meaning-based (embedding) ranking for the platform knowledge, served by a private embedding server.

Off unless AI_EMBEDDING_URL and AI_EMBEDDING_MODEL are set. The server must speak the OpenAI-compatible
`POST /v1/embeddings` API (llama.cpp `llama-server --embedding`, for example) and must be on loopback, because the
question can contain patient details. Run it apart from the chat router: the router keeps one model in memory, so
an embedding model there would unload the chat model.

The corpus is embedded once in a background thread. Until that finishes, or whenever the server fails, search
falls back to lexical ranking only, so the assistant never waits on this layer.

Guide vectors are cached in SQLite (AI_EMBEDDING_CACHE_PATH), keyed by model name and a hash of the text, so a
restart only embeds guides that changed. Only knowledge text is cached; question vectors never are.
"""

from __future__ import annotations

import hashlib
import logging
import math
import os
import sqlite3
import threading
from array import array
from collections.abc import Callable, Sequence
from pathlib import Path
from urllib.parse import urlsplit

import httpx

log = logging.getLogger(__name__)

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
BATCH_SIZE = 32
QUERY_TIMEOUT_S = 3.0
CORPUS_TIMEOUT_S = 120.0
MAX_TEXT_CHARS = 2000

Embed = Callable[[Sequence[str]], list[list[float]]]


def _unit(vector: Sequence[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vector))
    return [v / norm for v in vector] if norm else []


class HttpEmbedder:
    """Client for a private OpenAI-compatible embeddings endpoint."""

    def __init__(self, url: str, model: str, *, api_key: str | None = None):
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or parts.hostname not in LOOPBACK_HOSTS:
            raise ValueError("AI_EMBEDDING_URL must be a loopback http(s) address; questions may hold patient data.")
        self.endpoint = url.rstrip("/") + ("" if url.rstrip("/").endswith("/embeddings") else "/v1/embeddings")
        self.model = model
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}

    def __call__(self, texts: Sequence[str], *, timeout: float = QUERY_TIMEOUT_S) -> list[list[float]]:
        response = httpx.post(self.endpoint, json={"model": self.model, "input": [t[:MAX_TEXT_CHARS] for t in texts]},
                              headers=self._headers, timeout=timeout)
        response.raise_for_status()
        data = sorted(response.json()["data"], key=lambda item: item["index"])
        if len(data) != len(texts):
            raise ValueError("The embedding server returned a different number of vectors.")
        return [[float(v) for v in item["embedding"]] for item in data]


class SemanticIndex:
    """Unit vectors per chunk id, filled in the background; `rank` returns nothing until the index is ready."""

    def __init__(self, embed: Embed, *, corpus_embed: Embed | None = None, cache_path: Path | str | None = None,
                 cache_model: str = ""):
        self._embed = embed
        self._corpus_embed = corpus_embed or embed
        self._cache_path = Path(cache_path) if cache_path else None
        self._cache_model = cache_model
        self._vectors: dict[str, list[float]] = {}
        self._ready = threading.Event()
        self.failed = False

    @property
    def ready(self) -> bool:
        return self._ready.is_set()

    def wait(self, timeout: float | None = None) -> bool:
        """Block until the index is ready (tests, warm-up checks); False on timeout or failure."""
        return self._ready.wait(timeout)

    def build(self, items: Sequence[tuple[str, str]]) -> None:
        """Embed (chunk_id, text) pairs. Runs synchronously; use `start` for the background build."""
        try:
            keys = {chunk_id: self._key(text) for chunk_id, text in items}
            cached = self._load_cache(set(keys.values()))
            # Identical texts (some guides repeat across languages) are embedded once.
            missing = list({keys[cid]: text for cid, text in items if keys[cid] not in cached}.items())
            fresh: dict[str, list[float]] = {}
            for i in range(0, len(missing), BATCH_SIZE):
                batch = missing[i:i + BATCH_SIZE]
                for (key, _), vector in zip(batch, self._corpus_embed([text for _, text in batch]), strict=True):
                    if unit := _unit(vector):
                        fresh[key] = unit
            self._save_cache(fresh, set(keys.values()))
            known = cached | fresh
            vectors = {cid: known[key] for cid, key in keys.items() if key in known}
            log.info("Semantic index ready: %d chunks, %d texts embedded now, %d from cache", len(vectors),
                     len(fresh), len(cached))
            self._vectors = vectors
            self._ready.set()
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            self.failed = True
            log.warning("Semantic index not built; lexical search only (%s)", type(exc).__name__)

    def _key(self, text: str) -> str:
        return hashlib.sha256(f"{self._cache_model}\0{text}".encode()).hexdigest()

    def _connect(self) -> sqlite3.Connection | None:
        if self._cache_path is None:
            return None
        try:
            self._cache_path.parent.mkdir(parents=True, exist_ok=True)
            db = sqlite3.connect(self._cache_path)
            db.execute("CREATE TABLE IF NOT EXISTS embeddings (model TEXT NOT NULL, key TEXT NOT NULL, "
                       "vec BLOB NOT NULL, PRIMARY KEY (model, key))")
            return db
        except (sqlite3.Error, OSError) as exc:
            # A broken cache only costs a slower start; it is left in place for someone to look at.
            log.warning("Embedding cache unusable; embedding without it (%s)", type(exc).__name__)
            return None

    def _load_cache(self, keys: set[str]) -> dict[str, list[float]]:
        db = self._connect()
        if db is None:
            return {}
        try:
            rows = db.execute("SELECT key, vec FROM embeddings WHERE model = ?", (self._cache_model,)).fetchall()
            return {key: list(array("f", vec)) for key, vec in rows if key in keys}
        except sqlite3.Error as exc:
            log.warning("Embedding cache unreadable; embedding without it (%s)", type(exc).__name__)
            return {}
        finally:
            db.close()

    def _save_cache(self, fresh: dict[str, list[float]], current: set[str]) -> None:
        db = self._connect()
        if db is None:
            return
        try:
            with db:
                db.executemany("INSERT OR REPLACE INTO embeddings (model, key, vec) VALUES (?, ?, ?)",
                               [(self._cache_model, key, array("f", vec).tobytes()) for key, vec in fresh.items()])
                # Drop this model's vectors for guides that no longer exist, so the cache does not grow forever.
                stale = [(self._cache_model, key) for (key,) in
                         db.execute("SELECT key FROM embeddings WHERE model = ?", (self._cache_model,))
                         if key not in current]
                db.executemany("DELETE FROM embeddings WHERE model = ? AND key = ?", stale)
        except sqlite3.Error as exc:
            log.warning("Embedding cache not saved (%s)", type(exc).__name__)
        finally:
            db.close()

    def start(self, items: Sequence[tuple[str, str]]) -> threading.Thread:
        thread = threading.Thread(target=self.build, args=(list(items),), name="his-ai-semantic-index", daemon=True)
        thread.start()
        return thread

    def rank(self, query: str, candidate_ids: Sequence[str], *, limit: int = 20) -> dict[str, int]:
        """1-based rank of the closest candidates by cosine similarity; empty when unavailable."""
        if not self.ready or not query.strip():
            return {}
        try:
            q = _unit(self._embed([query])[0])
        except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError) as exc:
            log.warning("Query embedding failed; lexical search only (%s)", type(exc).__name__)
            return {}
        if not q:
            return {}
        scored = [(sum(a * b for a, b in zip(q, vec, strict=False)), cid)
                  for cid in candidate_ids if (vec := self._vectors.get(cid))]
        scored.sort(reverse=True)
        return {cid: i for i, (_, cid) in enumerate(scored[:limit], start=1)}


def from_environment() -> SemanticIndex | None:
    url, model = os.environ.get("AI_EMBEDDING_URL", "").strip(), os.environ.get("AI_EMBEDDING_MODEL", "").strip()
    if not url or not model:
        return None
    embedder = HttpEmbedder(url, model, api_key=os.environ.get("AI_EMBEDDING_API_KEY") or None)
    cache = os.environ.get("AI_EMBEDDING_CACHE_PATH", "").strip() or default_cache_path()
    return SemanticIndex(embedder, corpus_embed=lambda texts: embedder(texts, timeout=CORPUS_TIMEOUT_S),
                         cache_path=cache, cache_model=model)


def default_cache_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".cache")
    return Path(base) / "HIS_AI" / "cache" / "embeddings.sqlite3"
