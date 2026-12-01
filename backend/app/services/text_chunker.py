import re
from bisect import bisect_right
from dataclasses import dataclass
from uuid import UUID

from app.models import DocumentPage


BOUNDARIES = (
    re.compile(r"\r?\n[^\S\r\n]*\r?\n"),
    re.compile(r'[.!?。！？]+["\'”’)]*(?=\s|$)|[。！？]+'),
    re.compile(r"\r?\n"),
)


@dataclass(frozen=True)
class PageChunk:
    document_id: UUID
    project_id: UUID
    page_number: int
    chunk_index: int
    chunk_text: str
    start_char: int
    end_char: int


def chunk_page(
    page: DocumentPage, project_id: UUID, tokenize, *, size: int, overlap: int, minimum: int
) -> list[PageChunk]:
    if not (0 <= overlap < size and 1 <= minimum <= size):
        raise ValueError("Chunk sizes and overlap are incompatible")
    text = page.content
    if not text.strip():
        return []
    tokens = tokenize(text, add_special_tokens=False, truncation=False, return_offsets_mapping=True)
    offsets = [(start, end) for start, end in tokens["offset_mapping"] if end > start]
    if not offsets:
        return []
    if len(tokens["input_ids"]) <= size:
        start_char = len(text) - len(text.lstrip())
        end_char = len(text.rstrip())
        return [PageChunk(page.document_id, project_id, page.page_number, 0,
                          text[start_char:end_char], start_char, end_char)]
    token_starts = [start for start, _ in offsets]
    token_ends = [end for _, end in offsets]
    boundaries = [
        sorted({bisect_right(token_ends, match.end()) for match in pattern.finditer(text)})
        for pattern in BOUNDARIES
    ]

    chunks = []
    start = 0
    while start < len(offsets):
        end = min(start + size, len(offsets))
        if end < len(offsets):
            # Prefer natural breaks in the latter half of the window while making forward progress.
            earliest = start + max(minimum, overlap + 1, size // 2)
            latest = min(end, len(offsets) - max(0, minimum - overlap))
            for breaks in boundaries:
                position = bisect_right(breaks, latest) - 1
                if position >= 0 and breaks[position] >= earliest:
                    end = breaks[position]
                    break
            else:
                if latest >= earliest:
                    end = latest

        first_char = token_starts[start] if start else 0
        # A slice starting within a word can tokenize differently from that part of the whole page.
        while end > start:
            last_char = max(token_starts[end], token_ends[end - 1]) if end < len(offsets) else len(text)
            raw = text[first_char:last_char]
            chunk_text = raw.strip()
            start_char = first_char + len(raw) - len(raw.lstrip())
            end_char = start_char + len(chunk_text)
            if len(tokenize(chunk_text, add_special_tokens=False, truncation=False)["input_ids"]) <= size:
                break
            end -= 1
        else:
            raise ValueError("Could not fit text into the configured token limit")
        chunks.append(PageChunk(page.document_id, project_id, page.page_number, len(chunks),
                                chunk_text, start_char, end_char))
        if end == len(offsets):
            break
        start = max(start + 1, end - overlap)
    return chunks
