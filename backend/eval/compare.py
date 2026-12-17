"""Offline retrieval benchmark. --generate additionally calls the configured chat provider."""
import argparse
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from app.config import get_settings
from app.models import DocumentPage
from app.schemas.search import SearchResult
from app.services.document_extractor import extract_pdf
from app.services.document_index import embedding_text
from app.services.embedding_service import embedding_service as encoder, query_input
from app.services.hybrid import finalize, fuse, lexical_index, cross_encoder
from app.services.rag import answer_question
from app.services.text_chunker import chunk_page
from app.services.vector_store import VectorStore

ROOT = Path(__file__).parent


def matches(case, name, page):
    start, end = case["expected_pages"]
    return name == case["expected_document"] and start <= page <= end


def citation_counts(case, response):
    cited = [s for s in response.sources if s.source_id in response.cited_source_ids]
    return sum(matches(case, s.filename, s.page_number) for s in cited), len(cited)


def corpus(path):
    cfg = get_settings()
    pages = extract_pdf(path)
    doc, project = uuid4(), uuid4()
    chunks, texts = [], []
    for page in pages:
        stored = DocumentPage(document_id=doc, page_number=page.page_number, content=page.content)
        for chunk in chunk_page(stored, project, encoder.tokenize, size=min(cfg.chunk_size, encoder.token_limit),
                                overlap=cfg.chunk_overlap, minimum=cfg.min_chunk_size):
            chunks.append(chunk)
            texts.append(embedding_text(chunk, page.content))
    index = VectorStore.create(encoder.dimension)
    VectorStore.add(index, list(range(len(chunks))), encoder.embed(texts))
    return index, chunks, lexical_index((i, c.chunk_text) for i, c in enumerate(chunks))


async def compare(provider=None):
    cfg = get_settings()
    cases = json.loads((ROOT / "questions.json").read_text())
    path = ROOT.parents[1] / "output/pdf/SQL-Joins.pdf"
    index, chunks, lexical = corpus(path)
    vectors = encoder.embed([query_input(q["question"]) for q in cases])
    k = cfg.chat_top_k
    report = ["# SQL joins retrieval evaluation", "",
              f"{len(cases)} questions, {len(chunks)} chunks. Embeddings `{cfg.embedding_model}`. "
              f"Chunk size/overlap/minimum {cfg.chunk_size}/{cfg.chunk_overlap}/{cfg.min_chunk_size}. "
              f"Cosine floor {cfg.min_similarity}, RRF k={cfg.rrf_k}, duplicate ratio {cfg.duplicate_ratio}. "
              f"Reranker `{cfg.rerank_model}`. Candidate depth {max(20, k)}.",
              f"Generation via {provider.name} / {provider.model}." if provider else "Generation disabled. Citation accuracy unmeasured.",
              "", f"| Method | Hit@1 | Hit@3 | Hit@5 | Hit@K ({k}) | Citation page accuracy |",
              "|---|---:|---:|---:|---:|---:|"]
    for method, lex, rerank in [("Vector-only", None, False), ("Hybrid", lexical, False),
                                ("Hybrid + reranking", lexical, True)]:
        if rerank and cross_encoder(cfg.rerank_model) is None:
            report.append(f"| {method} (unavailable) | — | — | — | — | — |")
            continue
        hits = [0] * 4
        correct = total = 0
        for case, vector in zip(cases, vectors, strict=True):
            query = case["question"]
            raw = VectorStore.search(index, vector[None, :], max(20, k))
            keys = fuse(raw, query, lex, max(20, k))
            candidates = [SearchResult(
                chunk_id=uuid4(), document_id=chunks[i].document_id, document_name=path.name,
                page_number=chunks[i].page_number, chunk_text=chunks[i].chunk_text,
                similarity_score=float(vector @ index.reconstruct(i)),
            ) for i in keys]
            results = finalize(query, candidates, max(k, 5), rerank, strict=True)
            for pos, depth in enumerate((1, 3, 5, k)):
                hits[pos] += any(matches(case, s.document_name, s.page_number) for s in results[:depth])
            if provider:
                good, cited = citation_counts(case, await answer_question(query, results[:k], provider))
                correct += good
                total += cited
        metrics = [f"{h / len(cases):.1%}" for h in hits]
        metrics.append(f"{correct / total:.1%} ({correct}/{total})" if total else "—")
        report.append("| " + " | ".join([method, *metrics]) + " |")
    report.extend(["", "This three-page example tests page retrieval only. High Hit@K on a tiny corpus "
                   "does not establish answer quality or performance on larger projects."])
    output = "\n".join(report) + "\n"
    (ROOT / "results.md").write_text(output, encoding="utf8")
    print(output.encode("ascii", "replace").decode())


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--generate", action="store_true")
    if not parser.parse_args().generate:
        return await compare()
    from app.deps import select_provider
    from app.main import lifespan, app

    async with lifespan(app) as state:
        request = SimpleNamespace(state=SimpleNamespace(**state))
        await compare(select_provider(request, "chat"))


if __name__ == "__main__":
    asyncio.run(main())
