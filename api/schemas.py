from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ResumeInput(Record):
    text: str


class Profile(Record):
    name: str
    email: str
    phone: str
    location: str
    education: list[str]
    skills: list[str]
    experience: list[str]
    projects: list[str]
    certifications: list[str]
    links: list[str]


class Role(Record):
    title: str
    seniority: Literal["internship", "entry", "mid", "senior"]
    keywords: list[str]
    locations: list[str]


class Targets(Record):
    roles: list[Role]


class Filters(Record):
    location: str = Field(default="", max_length=120)
    remote: Literal["any", "remote", "onsite"] = "any"
    seniority: Literal["any", "internship", "entry", "mid", "senior"] = "any"
    min_salary: int = Field(default=0, ge=0, le=100_000_000)
    currency: Literal["INR", "USD", "GBP", "EUR", "CAD", "AUD"] = "INR"
    fresher: bool = True


class HuntInput(Record):
    targets: Targets
    filters: Filters


class Job(Record):
    title: str
    company: str
    location: str
    url: str
    description: str
    source: str
    remote: bool
    onsite: bool
    salary: int | None
    currency: str | None
    seniority: str
    score: int


class HuntOutput(Record):
    jobs: list[Job]
    sources: dict[str, str]


class ValidationInput(Record):
    jobs: list[Job]


class ValidationOutput(Record):
    jobs: list[Job]
    rejected: int


class WriterInput(Record):
    profile: Profile
    job: Job


class Draft(Record):
    summary: str
    cover_letter: str
    answers: list[str]
    evidence: list[str]


class ApplicationInput(Record):
    action: Literal["approve", "applied", "failed", "interview"]
    daily_limit: int = Field(default=5, ge=1, le=30)


class ApplicationOutput(Record):
    status: Literal["Found", "Ready", "Applied", "Failed", "Interview"]
    follow_up_at: str | None
