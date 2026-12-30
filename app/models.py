from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Call(Strict):
    text: str = Field(min_length=1, max_length=30000)
    call_time: str | None = Field(None, max_length=40)
    phone: str | None = Field(None, max_length=32)
    use_llm: bool = False
    separate_speakers: bool = False
    use_web: bool = False


class Lead(Strict):
    company_name: str | None = None
    industry: str | None = None
    area: str | None = None
    contact_name: str | None = None
    contact_title: str | None = None
    phone: str | None = None
    intent_level: Literal["high", "medium", "low"]
    intent_reason: str
    demand_summary: str | None = None
    mendian: str | None = None
    shejishi: str | None = None
    call_time: str | None = None
    next_action: str
    confidence_score: float = Field(ge=0, le=1)
    need_human_review: bool


class Turn(Strict):
    id: int
    role: Literal["客户", "销售", "未知"]
    text: str
    second: int | None = None


class Fact(Strict):
    field: Literal[
        "company",
        "excluded",
        "correction",
        "industry",
        "area",
        "contact_name",
        "contact_title",
        "phone",
        "demand_summary",
        "mendian",
        "shejishi",
        "need",
        "timing",
        "action",
        "payment",
        "authority",
        "fit",
        "negative",
        "route",
    ]
    value: str = Field(min_length=1, max_length=160)
    turn: int
    quote: str = Field(min_length=1, max_length=240)
    source: Literal["客户", "销售", "未知", "附和"]


class Judgment(Strict):
    level: Literal["high", "medium", "low", "service", "unknown"]
    reason: str = Field(min_length=1, max_length=300)
    quotes: list[str] = Field(max_length=5)


class Extraction(Strict):
    judgment: Judgment
    facts: list[Fact] = Field(max_length=100)


class Enterprise(Strict):
    name: str = Field(min_length=2, max_length=100)
    area: str = ""
    industry: str = ""
    aliases: list[str] = Field(default_factory=list, max_length=30)
    source: str = Field(min_length=1, max_length=200)

    @field_validator("aliases")
    @classmethod
    def valid_alias(cls, items):
        if any(len(s) < 2 or len(s) > 80 for s in items):
            raise ValueError("别名长度应为 2 至 80")
        return items


class Review(Strict):
    version: int = Field(ge=1)
    changes: dict[str, str | None]
    reason: str = Field(min_length=1, max_length=500)
    verified_alias: str | None = Field(None, min_length=2, max_length=60)
