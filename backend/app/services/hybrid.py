"""Small, revision-scoped lexical indexes and rank fusion for project search."""
import logging
import re
from collections import OrderedDict, defaultdict
from functools import lru_cache
from threading import Lock

from rank_bm25 import BM25Plus
from sqlalchemy import select

from app.config import get_settings
from app.models import DocumentChunk

logger = logging.getLogger(__name__)
_cache = OrderedDict()
_lock = Lock()
_stop = set("a an is are how what why when where which the does do of in and or to for".split())


def words(text):
    return [w for w in re.findall(r"\w+", text.casefold()) if w not in _stop]


def lexical_index(rows):
    ids, corpus = [], []
    for key, text in rows:
        terms = words(text)
        if terms:
            ids.append(key)
            corpus.append(terms)
    return ids, BM25Plus(corpus, delta=0) if ids else None


def project_index(db, project, ids):
    key = (project.user_id, project.id, project.vector_revision, frozenset(ids) if ids else None)
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
    stmt = select(DocumentChunk.faiss_id, DocumentChunk.chunk_text).where(DocumentChunk.project_id == project.id)
    if ids is not None:
        stmt = stmt.where(DocumentChunk.document_id.in_(ids))
    index = lexical_index(db.execute(stmt.order_by(DocumentChunk.faiss_id)))
    with _lock:
        for old in list(_cache):
            if old[:2] == key[:2] and old[2] != key[2]:
                del _cache[old]
        _cache[key] = index
        if len(_cache) > 16:
            _cache.popitem(last=False)
    return index


def fuse(hits, query, lexical, limit):
    settings = get_settings()
    ranks = [[key for key, score in hits if score >= settings.min_similarity]]
    if lexical and lexical[1] is not None:
        ids, bm25 = lexical
        scores = bm25.get_scores(words(query))
        ranks.append([ids[i] for i in (-scores).argsort(kind="stable")[:limit] if scores[i] > 0])
    fused = defaultdict(float)
    for ranking in ranks:
        for rank, key in enumerate(ranking, 1):
            fused[key] += 1 / (settings.rrf_k + rank)
    return sorted(fused, key=fused.get, reverse=True)


def duplicate(a, b):
    if a.document_id != b.document_id:
        return False
    left, right = (" ".join(i.chunk_text.casefold().split()) for i in (a, b))
    if left == right:
        return True
    if a.page_number != b.page_number:
        return False
    ratio = get_settings().duplicate_ratio
    if None not in (a.start_char, a.end_char, b.start_char, b.end_char):
        overlap = min(a.end_char, b.end_char) - max(a.start_char, b.start_char)
        if overlap >= ratio * min(a.end_char - a.start_char, b.end_char - b.start_char):
            return True
    def trigrams(text):
        tokens = text.split()
        return set(zip(tokens, tokens[1:], tokens[2:]))

    x, y = trigrams(left), trigrams(right)
    return bool(x and y and len(x & y) >= ratio * len(x | y))


@lru_cache(maxsize=1)
def cross_encoder(model):
    try:
        from sentence_transformers import CrossEncoder
        return CrossEncoder(model, device="cpu")
    except Exception:
        logger.exception("Reranker unavailable, using hybrid order")
        return None


def finalize(query, candidates, top_k, rerank, *, strict=False):
    kept = []
    for item in candidates:
        if not any(duplicate(item, other) for other in kept):
            kept.append(item)
            if len(kept) == (max(20, top_k) if rerank else top_k):
                break
    if rerank and kept:
        model = cross_encoder(get_settings().rerank_model)
        if model is None and strict:
            raise RuntimeError("Reranker unavailable")
        if model is not None:
            try:
                scores = model.predict([(query, item.chunk_text) for item in kept])
                kept = [item for _, item in sorted(zip(scores, kept, strict=True), key=lambda p: -p[0])]
            except Exception:
                if strict:
                    raise
                logger.exception("Reranking failed, using hybrid order")
    return kept[:top_k]
