from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

QuestionType = Literal["mcq", "short_answer"]
OptionId = Literal["A", "B", "C", "D"]
QuizType = Literal["mcq", "short_answer", "mixed"]


class QuizRequest(BaseModel):
    type: QuizType
    question_count: int = Field(default=5, ge=3, le=8, strict=True)


class QuizOption(BaseModel):
    id: OptionId
    text: str


class PublicQuestion(BaseModel):
    id: str
    type: QuestionType
    question: str
    options: list[QuizOption] | None = None


class Citation(BaseModel):
    filename: str
    page_number: int
    excerpt: str


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_id: str = Field(min_length=1, max_length=32)
    option_id: OptionId | None = None
    text: str | None = Field(default=None, max_length=2000)


class QuizSubmission(BaseModel):
    answers: list[Answer] = Field(max_length=8)


class QuestionResult(BaseModel):
    question: PublicQuestion
    selected_option_id: OptionId | None = None
    correct_option_id: OptionId | None = None
    is_correct: bool | None = None
    response_text: str | None = None
    reference_answer: str | None = None
    key_points: list[str] = Field(default_factory=list)
    evaluation_guidance: str | None = None
    explanation: str
    citation: Citation


class QuizMetadata(BaseModel):
    quiz_id: UUID
    document_id: UUID
    filename: str
    expires_at: datetime


class ActiveQuiz(QuizMetadata):
    status: Literal["active"] = "active"
    questions: list[PublicQuestion]


class QuizResult(QuizMetadata):
    status: Literal["submitted"] = "submitted"
    mcq_correct: int
    mcq_total: int
    results: list[QuestionResult]


class InsufficientQuiz(BaseModel):
    status: Literal["insufficient_content"] = "insufficient_content"
    detail: str = "The document did not support enough distinct questions. Try fewer questions or another document."


class QuizModelOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Candidate(QuizModelOutput):
    type: QuestionType
    question: str
    options: list[str] = Field(default_factory=list)
    correct_option_id: OptionId | None = None
    explanation: str = ""
    reference_answer: str | None = None
    key_points: list[str] = Field(default_factory=list)
    evaluation_guidance: str | None = None
    segment_id: str
    excerpt: str


class CandidateEvidence(QuizModelOutput):
    question: str
    segment_id: str
    excerpt: str


class MCQDraft(CandidateEvidence):
    options: list[str]
    correct_option_id: OptionId | None
    explanation: str


class ShortAnswerDraft(CandidateEvidence):
    reference_answer: str
    key_points: list[str]
    evaluation_guidance: str


class Candidates(QuizModelOutput):
    mcq: list[MCQDraft]
    short_answer: list[ShortAnswerDraft]

    def items(self) -> list[Candidate]:
        return [
            *(Candidate(type="mcq", **draft.model_dump()) for draft in self.mcq),
            *(Candidate(type="short_answer", **draft.model_dump(), explanation=draft.evaluation_guidance)
              for draft in self.short_answer),
        ]


class Verdict(QuizModelOutput):
    id: str
    verdict: Literal["supported", "unsupported", "ambiguous", "duplicate"]
    correct_option_ids: list[OptionId]


class Review(QuizModelOutput):
    verdicts: list[Verdict]
