from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.schemas.chat import ChatSource

ExamMarks = Literal[2, 5, 10]


class ExamAnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=512)]
    marks: ExamMarks

    @field_validator("marks", mode="before")
    @classmethod
    def allowed_marks(cls, value: object) -> int:
        if type(value) is not int:
            raise ValueError("Choose 2, 5, or 10 marks.")
        return value


class ExamSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    heading: str
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2400)]
    source_ids: list[str] = Field(min_length=1, max_length=8)


class ExamDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sections: list[ExamSection] = Field(max_length=8)


class ExamAnswerResponse(BaseModel):
    status: Literal["completed", "insufficient_content"]
    marks: ExamMarks
    answer: str
    sections: list[ExamSection]
    sources: list[ChatSource]
    provider: str
    model: str
