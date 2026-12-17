"""Shared answer depth and selection rules for chat and the dedicated exam tool."""
import re
from itertools import chain

TEACHING_STYLE = """
Teach in your own words. Treat the source as evidence, not as a paragraph to reproduce.
Answer the actual question in the opening sentence. Turn fragments into complete sentences.
Explain what the idea means, how it works and why it matters when the evidence permits.
Connect related facts with reasoning. Avoid copying sentences, slide headings, page furniture
or line breaks. Keep precise technical names, formulas, code and data intact. Use exact quotations
only if explicitly requested. Never fill gaps with outside material.
"""

MARKS_GUIDANCE = {
    2: "Give a direct, concise response covering every essential part and named type in a compact "
       "definition or list. Give each type its distinguishing feature. Skip introductory padding.",
    5: "Give a short introduction and explain the central points, how they work and why they matter. "
       "Include a relevant example or distinction where supported. Avoid repeating the definition.",
    10: "Give a detailed introduction and organize the answer into logical subsections. Explain mechanisms "
        "step by step, compare the cases, and include supported worked examples, formulas, applications "
        "and limitations. Synthesize the result without repeating earlier paragraphs.",
}
MAX_OUTPUT_TOKENS = {2: 512, 5: 1024, 10: 2048}
_MARK = r"(10|5|2)[ \t\-–—‑]*marks?\b"
_REQUEST = re.compile(r"\b" + _MARK, re.I)
# Only recognize labeled answer boundaries, never ordinary references to marks in prose.
_VERSION = re.compile(
    r"(?im)^[ \t#>*_\-]*(?:\d+[.)][ \t]*)?(?:exam(?:[ -]style)?[ \t]+)?"
    r"(?:answer[ \t]*(?:for|[:(])?[ \t]*)?"
    + _MARK + r"(?:[ \t-]+(?:exam[ -])?(?:answer|response|version|question))?"
    r"(?:[ \t]*\([^)\n]{1,60}\))?[ \t)*_]*(?=[:–—\-]|\r?$)[:–—\-*_ \t]*"
)


def requested_marks(question: str) -> int | None:
    for match in _REQUEST.finditer(question):
        before, after = question[:match.start()], question[match.end():]
        if re.search(r"\b(?:no|without|not|avoid|don't include)\s+(?:a\s+)?$", before, re.I):
            continue
        if (re.search(r"\b(?:for|in|worth|of)\s*$", before, re.I)
                or re.match(r"\s*(?:answer|response|version|question)\b", after, re.I)
                or not after.strip(" .?!()[]:-")
                or not before.strip(" ([")):
            return int(match[1])
    return None


def select_version(units, marks: int | None):
    """Keep only one version, including when a heading and its body span JSON units."""
    active = None
    parts = []
    seen = set()
    for unit in units:
        heading = getattr(unit, "heading", "")
        label = _VERSION.match(heading)
        if label:
            active = int(label[1])
            heading = heading[label.end():].strip()
        start = 0
        for boundary in chain(_VERSION.finditer(unit.text), [None]):
            text = unit.text[start:boundary.start() if boundary else None].strip()
            if text:
                parts.append((active, unit, heading, text))
            if boundary:
                active = int(boundary[1])
                start = boundary.end()
                heading = ""
    selected = marks if marks and any(part[0] == marks for part in parts) else None
    result = []
    for version, unit, heading, text in parts:
        if version != selected or text in seen:
            continue
        seen.add(text)
        changes = {"text": text}
        if hasattr(unit, "heading"):
            changes["heading"] = heading
        result.append(unit.model_copy(update=changes))
    return result
