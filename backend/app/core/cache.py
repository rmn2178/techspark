"""Provenance tagging and content-hash caching utilities.

Inputs/Outputs: Stable SHA-256 content hashes for run IDs and bounded in-memory artifact cache.
Conventions: Stateless by construction — cache misses recompute deterministically.
"""

from __future__ import annotations

import hashlib
import json
from collections import OrderedDict
from typing import Any, Generic, Literal, TypeVar

from backend.app.core.compat import StrictModel

ProvenanceType = Literal["real", "simulated"]

T = TypeVar("T")


class ProvenanceRecord(StrictModel):
    """Metadata describing the origin and licence of a dataset or output."""

    dataset: str
    provenance: ProvenanceType
    source: str
    licence: str
    attribution: str


def compute_content_hash(payload: dict[str, Any], length: int = 16) -> str:
    """Compute a deterministic hex SHA-256 prefix over canonical JSON."""
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:length]


class BoundedCache(Generic[T]):
    """Simple LRU cache with a fixed entry limit to bound memory usage."""

    def __init__(self, max_items: int = 32) -> None:
        self._max_items = max(1, max_items)
        self._store: OrderedDict[str, T] = OrderedDict()

    def get(self, key: str) -> T | None:
        if key not in self._store:
            return None
        self._store.move_to_end(key)
        return self._store[key]

    def set(self, key: str, value: T) -> None:
        self._store[key] = value
        self._store.move_to_end(key)
        while len(self._store) > self._max_items:
            self._store.popitem(last=False)

    def clear(self) -> None:
        self._store.clear()

    def __len__(self) -> int:
        return len(self._store)
