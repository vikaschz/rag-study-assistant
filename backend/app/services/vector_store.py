import hashlib
import logging
import os
import tempfile
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path
from threading import Lock
from uuid import UUID

import faiss
import numpy as np
from filelock import FileLock

from app.config import get_settings

logger = logging.getLogger(__name__)
FORMAT = b"STUDY-FAISS-2\n"
LOCK_TIMEOUT = 120


class VectorStore:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self._cache = OrderedDict()
        self._cache_lock = Lock()

    def path(self, project_id: UUID) -> Path:
        return self.root / f"{project_id.hex}.faiss"

    def lock(self, project_id: UUID) -> FileLock:
        self.root.mkdir(parents=True, exist_ok=True)
        return FileLock(self.path(project_id).with_suffix(".lock"), timeout=LOCK_TIMEOUT)

    @staticmethod
    def create(dimension: int):
        return faiss.IndexIDMap2(faiss.IndexFlatIP(dimension))

    @staticmethod
    def add(index, ids: list[int], vectors: np.ndarray) -> None:
        if len(set(ids)) != len(ids) or vectors.shape != (len(ids), index.d):
            raise ValueError("Invalid vector IDs or dimensions")
        if ids:
            index.add_with_ids(vectors, np.asarray(ids, dtype=np.int64))

    @staticmethod
    def remove(index, ids: list[int]) -> None:
        if ids:
            index.remove_ids(np.asarray(ids, dtype=np.int64))

    @staticmethod
    def search(index, query: np.ndarray, top_k: int, *, allowed_ids: list[int] | None = None) -> list[tuple[int, float]]:
        if not index.ntotal or allowed_ids == []:
            return []
        if allowed_ids is None:
            scores, ids = index.search(query, min(top_k, index.ntotal))
        else:
            selector = faiss.IDSelectorBatch(np.asarray(allowed_ids, dtype=np.int64))
            params = faiss.SearchParameters(sel=selector)
            scores, ids = index.search(query, min(top_k, len(allowed_ids)), params=params)
        return [(int(key), float(np.clip(score, -1, 1))) for key, score in zip(ids[0], scores[0]) if key >= 0]

    @staticmethod
    def _header(revision: UUID) -> bytes:
        model = hashlib.sha256(get_settings().embedding_model.encode()).digest()
        return FORMAT + revision.bytes + model

    def load(self, project_id: UUID, revision: UUID | None, dimension: int | None = None):
        if revision is None:
            return None
        path = self.path(project_id)
        header = self._header(revision)
        try:
            stat = path.stat()
            key = (header, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
            with self._cache_lock:
                cached = self._cache.get(project_id)
                if cached and cached[0] == key:
                    self._cache.move_to_end(project_id)
                    index = cached[1]
                    return index if dimension is None or index.d == dimension else None
            with path.open("rb") as source:
                if source.read(len(header)) != header:
                    return None
                checksum = source.read(32)
                payload = source.read()
            if hashlib.sha256(payload).digest() != checksum:
                raise ValueError("Vector index checksum mismatch")
            index = faiss.deserialize_index(np.frombuffer(payload, dtype=np.uint8))
            if (not isinstance(index, faiss.IndexIDMap2) or index.metric_type != faiss.METRIC_INNER_PRODUCT
                    or (dimension is not None and index.d != dimension)):
                raise ValueError("Incompatible vector index")
            with self._cache_lock:
                self._cache[project_id] = (key, index)
                self._cache.move_to_end(project_id)
                if len(self._cache) > 16:
                    self._cache.popitem(last=False)
            return index
        except FileNotFoundError:
            return None
        except (OSError, RuntimeError, ValueError):
            logger.warning("Could not load vector index for project %s", project_id, exc_info=True)
            return None

    def save(self, project_id: UUID, revision: UUID, index) -> None:
        payload = faiss.serialize_index(index)
        target = tempfile.NamedTemporaryFile(dir=self.root, prefix=".index-", delete=False)
        path = Path(target.name)
        try:
            with target:
                target.write(self._header(revision))
                target.write(hashlib.sha256(payload).digest())
                target.write(payload)
                target.flush()
                os.fsync(target.fileno())
            os.replace(path, self.path(project_id))
        finally:
            path.unlink(missing_ok=True)
        self.evict(project_id)

    def evict(self, project_id: UUID) -> None:
        with self._cache_lock:
            self._cache.pop(project_id, None)

    def discard(self, project_id: UUID) -> None:
        self.evict(project_id)
        self.path(project_id).unlink(missing_ok=True)


@lru_cache(maxsize=4)
def _get_vector_store(root: Path) -> VectorStore:
    return VectorStore(root)


def get_vector_store() -> VectorStore:
    return _get_vector_store(get_settings().vector_storage_path)
