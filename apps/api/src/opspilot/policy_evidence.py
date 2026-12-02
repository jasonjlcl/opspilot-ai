"""Policy evidence shared by the API, graph, and stored run results."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class PolicyCitation:
    doc_key: str
    revision: int
    title: str
    section: str
    effective_from: str
    effective_until: str | None
    start: int
    end: int
    excerpt: str


@dataclass(frozen=True, slots=True)
class MealCapAssessment:
    amount_cents: int
    cap_cents: int
    verdict: Literal["above_cap", "within_cap"]


@dataclass(frozen=True, slots=True)
class PolicyFinding:
    status: Literal["cited", "insufficient_evidence"]
    as_of: str | None
    citation: PolicyCitation | None = None
    method: Literal["phrase", "semantic"] | None = None
    meal_cap: MealCapAssessment | None = None
