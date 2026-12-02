"""Scoped lookup of published, versioned synthetic policy clauses."""

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import lru_cache
from hashlib import sha256
from importlib.resources import files
from math import fsum
from typing import Literal, Protocol

from pydantic import BaseModel, Field, TypeAdapter

from .delivery_store import Principal
from .fixtures import DEMO_DATE
from .policy_evidence import MealCapAssessment, PolicyCitation, PolicyFinding

_WORDS = re.compile(r"[a-z0-9]+")
_POLICY_WORDS = re.compile(
    r"\b(?:policy|rule|rules|escalation|reimbursement|approval|allowance|meal cap|domestic meal|"
    r"maintenance marker|initial response|review threshold|cycle count|scanner handover|dock appointment|"
    r"mileage claim|warehouse incident)\b", re.I,
)
_COMBINED_SEPARATOR = re.compile(r";|\band (?=(?:what|which|when|how|(?:our |the )?escalation rule)\b)", re.I)
_POLICY_KEY = re.compile(r"\b[A-Z]{2,8}-\d{3}\b", re.I)
_SECTION_REFERENCE = re.compile(r"(?:\bsection\s+|§\s*)(\d+(?:\.\d+)*)\b", re.I)
_SOURCE_TITLE = re.compile(r"# ([^\n<>]+)\n\n")
_SOURCE_SECTION = re.compile(r"## (\d+(?:\.\d+)*)\n\n([^\n<>]+)\n(?:\n(?=## )|\Z)")
_ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_MONTHS = (
    "january", "february", "march", "april", "may", "june", "july", "august",
    "september", "october", "november", "december",
)
_MONTH_NUMBER = {name: index for index, month in enumerate(_MONTHS, 1) for name in (month, month[:3])}
_NAMED_DATE = re.compile(
    r"\b(" + "|".join(_MONTH_NUMBER) + r")\.? +(\d{1,2})(?:,? +(20\d{2}))?\b", re.I,
)
_INCOMPLETE_DATE = re.compile(
    r"\bas of\b|\b(?:on|in|during)\s+(?:last|previous|20\d{2}|" + "|".join(_MONTH_NUMBER) + r")\b",
    re.I,
)
_SEMANTIC_MINIMUM = 0.65
_SEMANTIC_MARGIN = 0.045
_FOREIGN_SCOPE = re.compile(r"\b(?:international|cross border|overseas|foreign|customs)\b")
_AMOUNT = r"(\d{1,7}(?:\.\d{1,2})?)(?!\w|[.,]\d)"
_SGD_AMOUNT = re.compile(r"\bSGD\s+" + _AMOUNT, re.I)
_SGD = re.compile(r"\bSGD\b", re.I)
_MEAL_CAP = re.compile(r"\bcap for a standard domestic meal is SGD\s+" + _AMOUNT)
_CAP_CHECK = re.compile(
    r"\b(?:comply|(?:within|over|under|above|exceeds?) the (?:meal |reimbursement )?cap)\b", re.I,
)
POLICY_CANDIDATE_LIMIT = 5


class PolicyEmbeddings(Protocol):
    def passage(self, text: str) -> tuple[float, ...]: ...
    def query(self, text: str) -> tuple[float, ...]: ...


type CitationKey = tuple[str, int, str]


class PolicyRanker(Protocol):
    def __call__(
        self, principal: Principal, as_of: date, query: tuple[float, ...],
    ) -> list[tuple[float, CitationKey]]: ...


class _ManifestEntry(BaseModel):
    key: str = Field(pattern=r"^[A-Z]{2,8}-\d{3}$")
    revision: int = Field(ge=1)
    organization: str
    effective_from: date
    effective_until: date | None
    actors: frozenset[str] = Field(min_length=1)
    phrases: tuple[str, ...] = ()
    sections: dict[str, tuple[str, ...]] = Field(default_factory=dict)
    topic_groups: tuple[tuple[str, ...], ...] = ()
    section_topic_groups: dict[str, tuple[tuple[str, ...], ...]] = Field(default_factory=dict)
    source: str = Field(pattern=r"^[a-z]+-\d{3}-v\d+\.md$")
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


@dataclass(frozen=True, slots=True)
class _Policy:
    entry: _ManifestEntry
    citation: PolicyCitation
    phrases: tuple[str, ...]
    topic_groups: tuple[tuple[str, ...], ...]

    def allows(self, principal: Principal) -> bool:
        return self.entry.organization == principal.organization and principal.actor in self.entry.actors

    def applies(self, as_of: date) -> bool:
        end = self.entry.effective_until
        return self.entry.effective_from <= as_of and (end is None or as_of < end)

    def names(self, normalized: str) -> bool:
        return any(f" {alias} " in normalized for alias in self.phrases) or self.matches_topics(normalized)

    def matches_topics(self, normalized: str) -> bool:
        return bool(self.topic_groups) and all(
            any(f" {term} " in normalized for term in group) for group in self.topic_groups
        )


@lru_cache(maxsize=1)
def policy_corpus() -> tuple[_Policy, ...]:
    directory = files("opspilot").joinpath("data", "policies")
    manifest = TypeAdapter(list[_ManifestEntry]).validate_json(directory.joinpath("manifest.json").read_bytes())
    corpus: list[_Policy] = []
    identities: set[tuple[str, str, int]] = set()
    for entry in sorted(manifest, key=lambda row: (row.organization, row.key, row.effective_from)):
        identity = (entry.organization, entry.key, entry.revision)
        if identity in identities:
            raise ValueError("Duplicate policy revision")
        identities.add(identity)
        if entry.effective_until is not None and entry.effective_from >= entry.effective_until:
            raise ValueError("Invalid policy effective range")
        if corpus:
            prior = corpus[-1].entry
            if (prior.organization, prior.key) == identity[:2] and (
                prior.effective_until is None or entry.effective_from < prior.effective_until
            ):
                raise ValueError("Overlapping policy revisions")

        source = directory.joinpath(entry.source).read_bytes()
        if sha256(source).hexdigest() != entry.sha256:
            raise ValueError("Synthetic policy source does not match its manifest")
        document = source.decode("utf-8")
        heading = _SOURCE_TITLE.match(document)
        if heading is None or bool(entry.phrases) == bool(entry.sections) or (entry.sections and entry.topic_groups):
            raise ValueError("Expected a policy title and one set of section aliases")
        if not entry.section_topic_groups.keys() <= entry.sections.keys():
            raise ValueError("Policy topic groups must refer to existing manifest sections")
        title = heading[1]
        found = set()
        offset = heading.end()
        while offset < len(document):
            clause = _SOURCE_SECTION.match(document, offset)
            if clause is None or clause[1] in found:
                raise ValueError("Malformed or duplicate policy section")
            section, excerpt = clause.groups()
            aliases = entry.sections.get(section, entry.phrases)
            phrases = tuple(" ".join(_WORDS.findall(alias.casefold())) for alias in aliases)
            if not phrases or any(not phrase for phrase in phrases):
                raise ValueError("Each policy section needs at least one nonempty search phrase")
            raw_groups = entry.section_topic_groups.get(section, entry.topic_groups)
            topic_groups = tuple(
                tuple(" ".join(_WORDS.findall(term.casefold())) for term in group) for group in raw_groups
            )
            if any(not group or not all(group) for group in topic_groups):
                raise ValueError("Policy topic groups must contain nonempty terms")
            start, end = clause.span(2)
            citation = PolicyCitation(
                entry.key, entry.revision, title, section, entry.effective_from.isoformat(),
                entry.effective_until.isoformat() if entry.effective_until else None, start, end, excerpt,
            )
            corpus.append(_Policy(entry, citation, phrases, topic_groups))
            found.add(section)
            offset = clause.end()
        if not found or (entry.sections and found != entry.sections.keys()) or (entry.phrases and len(found) != 1):
            raise ValueError("Policy source and manifest sections must match exactly")
    return tuple(corpus)


def _looks_like_policy(question: str) -> bool:
    if _POLICY_WORDS.search(question) or _POLICY_KEY.search(question):
        return True
    normalized = _normalize(question)
    return any(policy.entry.section_topic_groups and policy.matches_topics(normalized) for policy in policy_corpus())


def _normalize(question: str) -> str:
    return " " + " ".join(_WORDS.findall(question.casefold())) + " "


def split_policy_question(question: str) -> tuple[str | None, str | None]:
    """Recognize a standalone policy ask or a delivery ask with a policy follow-up."""
    parts = _COMBINED_SEPARATOR.split(question, maxsplit=1)
    if len(parts) == 2 and _looks_like_policy(parts[1]) and not _looks_like_policy(parts[0]):
        return parts[0].strip(), parts[1].strip()
    if _looks_like_policy(question):
        return None, question
    return question, None


def explicit_question_dates(question: str) -> tuple[date | None, ...]:
    iso_dates = _ISO_DATE.findall(question)
    named_dates = _NAMED_DATE.findall(question)
    if len(iso_dates) + len(named_dates) > 1:
        return (None,)
    try:
        if iso_dates:
            return (date.fromisoformat(iso_dates[0]),)
        if named_dates:
            month, day, year = named_dates[0]
            month_number = _MONTH_NUMBER[month.casefold()]
            inferred_year = DEMO_DATE.year - ((month_number, int(day)) > (DEMO_DATE.month, DEMO_DATE.day))
            return (date(int(year) if year else inferred_year, month_number, int(day)),)
    except ValueError:
        return (None,)
    return ()


def _question_date(question: str, default: date = DEMO_DATE) -> date | None:
    dates = explicit_question_dates(question)
    if dates:
        return dates[0]
    return None if _INCOMPLETE_DATE.search(question) else default


def citation_key(citation: PolicyCitation) -> CitationKey:
    return citation.doc_key, citation.revision, citation.section


def passage_text(citation: PolicyCitation) -> str:
    return f"{citation.title}. {citation.excerpt}"


def _rank_candidates(
    question: str, eligible: list[_Policy], embeddings: PolicyEmbeddings,
    principal: Principal, as_of: date, ranker: PolicyRanker | None,
) -> list[tuple[float, PolicyCitation]]:
    if not eligible or len(_WORDS.findall(question)) < 3:
        return []
    query = embeddings.query(question)
    citations = {citation_key(policy.citation): policy.citation for policy in eligible}
    if ranker is None:
        scored = [
            (fsum(left * right for left, right in zip(query, embeddings.passage(passage_text(citation)), strict=True)), key)
            for key, citation in citations.items()
        ]
    else:
        scored = ranker(principal, as_of, query)
    if any(key not in citations for _, key in scored):
        return []
    scored.sort(key=lambda row: (-row[0], row[1]))
    return [(score, citations[key]) for score, key in scored[:POLICY_CANDIDATE_LIMIT]]


def ranked_policy_candidates(
    question: str, principal: Principal, embeddings: PolicyEmbeddings, *,
    as_of: date | None = None, ranker: PolicyRanker | None = None,
) -> list[PolicyCitation]:
    """Inspect scoped semantic candidates for evaluation, before answer thresholds."""
    as_of = as_of or _question_date(question)
    if as_of is None:
        return []
    eligible = [policy for policy in policy_corpus() if policy.allows(principal) and policy.applies(as_of)]
    return [citation for _, citation in _rank_candidates(question, eligible, embeddings, principal, as_of, ranker)]


def _semantic_match(
    question: str, eligible: list[_Policy], embeddings: PolicyEmbeddings,
    principal: Principal, as_of: date, ranker: PolicyRanker | None,
) -> PolicyCitation | None:
    scored = _rank_candidates(question, eligible, embeddings, principal, as_of, ranker)
    if not scored:
        return None
    best, citation = scored[0]
    if best >= _SEMANTIC_MINIMUM and (len(scored) == 1 or best - scored[1][0] >= _SEMANTIC_MARGIN):
        return citation
    return None


def _cited_policy(
    question: str, as_of: date, citation: PolicyCitation, method: Literal["phrase", "semantic"],
) -> PolicyFinding:
    meal_cap = None
    if (
        citation.doc_key == "EXP-001" and citation.section == "2.1"
        and "domestic meal" in question.casefold() and _CAP_CHECK.search(question)
    ):
        amounts = _SGD_AMOUNT.findall(question)
        cap = _MEAL_CAP.search(citation.excerpt)
        if len(amounts) == 1 and len(_SGD.findall(question)) == 1 and cap:
            amount_cents = int(Decimal(amounts[0]) * 100)
            cap_cents = int(Decimal(cap[1]) * 100)
            if amount_cents > 0:
                verdict = "above_cap" if amount_cents > cap_cents else "within_cap"
                meal_cap = MealCapAssessment(amount_cents, cap_cents, verdict)
    return PolicyFinding("cited", as_of.isoformat(), citation, method, meal_cap)


def lookup_policy(
    question: str, principal: Principal, *, as_of: date | None = None, embeddings: PolicyEmbeddings | None = None,
    ranker: PolicyRanker | None = None, default_date: date = DEMO_DATE,
) -> PolicyFinding:
    as_of = as_of or _question_date(question, default_date)
    if as_of is None:
        return PolicyFinding("insufficient_evidence", None)
    normalized = _normalize(question)
    corpus = policy_corpus()
    eligible = [policy for policy in corpus if policy.allows(principal) and policy.applies(as_of)]
    if _FOREIGN_SCOPE.search(normalized):
        return PolicyFinding("insufficient_evidence", as_of.isoformat())
    references = {reference.upper() for reference in _POLICY_KEY.findall(question)}
    if references:
        sections = set(_SECTION_REFERENCE.findall(question))
        if len(references) != 1 or len(sections) > 1:
            return PolicyFinding("insufficient_evidence", as_of.isoformat())
        candidates = [
            policy for policy in eligible
            if policy.entry.key in references and (not sections or policy.citation.section in sections)
        ]
        if len(candidates) > 1:
            candidates = [policy for policy in candidates if policy.names(normalized)]
        if len(candidates) == 1:
            return _cited_policy(question, as_of, candidates[0].citation, "phrase")
        return PolicyFinding("insufficient_evidence", as_of.isoformat())
    matches = [policy.citation for policy in eligible if policy.names(normalized)]
    if len(matches) == 1:
        return _cited_policy(question, as_of, matches[0], "phrase")
    if matches or embeddings is None:
        return PolicyFinding("insufficient_evidence", as_of.isoformat())
    if any(policy.names(normalized) for policy in corpus):
        return PolicyFinding("insufficient_evidence", as_of.isoformat())
    citation = _semantic_match(question, eligible, embeddings, principal, as_of, ranker)
    if citation is not None:
        return _cited_policy(question, as_of, citation, "semantic")
    return PolicyFinding("insufficient_evidence", as_of.isoformat())


def resolve_citation(principal: Principal, doc_key: str, revision: int, section: str) -> PolicyCitation | None:
    for policy in policy_corpus():
        citation = policy.citation
        if policy.allows(principal) and (citation.doc_key, citation.revision, citation.section) == (
            doc_key, revision, section,
        ):
            return citation
    return None
