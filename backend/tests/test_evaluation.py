from types import SimpleNamespace

from eval.compare import citation_counts, matches


def test_page_range_and_only_actual_citations():
    case = {"expected_document": "doc.pdf", "expected_pages": [2, 3]}
    assert not matches(case, "other.pdf", 2)
    assert matches(case, "doc.pdf", 3)
    sources = [SimpleNamespace(filename="doc.pdf", source_id=str(i), page_number=i) for i in range(1, 4)]
    assert citation_counts(case, SimpleNamespace(sources=sources, cited_source_ids=["1", "2"])) == (1, 2)
