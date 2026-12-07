"""Bounded local orchestration for investigations and approved simulations."""

import re
from calendar import monthrange
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, datetime
from pathlib import Path
from typing import Literal, NotRequired, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langsmith import tracing_context

from .capacity import CapacityPlan, read_capacity
from .delivery import (
    Analysis,
    DeliveryPlan,
    DeliveryStage,
    delivery_principal,
    delivery_scope,
    plan_delivery,
    read_delivery,
    recognizes_delivery,
    requested_months,
    summarize_delivery,
)
from .delivery_store import DeliveryReader, DeliveryRows
from .fixtures import DEMO_DATE
from .infrastructure import Diagnosis, Diagnostics, Evidence, Topic, classify, explain
from .ollama import DeliveryIntent, ModelUsage, OllamaError, OllamaMeasurements
from .policies import PolicyEmbeddings, PolicyRanker, explicit_question_dates, lookup_policy, split_policy_question
from .purchase_tool import apply_purchase_tool
from .purchases import PurchaseStage, PurchaseStore, SimulationApproval, SimulationResult

type IntentClassifier = Callable[[str], tuple[DeliveryIntent, OllamaMeasurements]]
_CAPACITY_REQUEST = re.compile(r"\b(?:how busy|congestion|(?:sort(?:ing)?|hub|warehouse) capacity|sort load)\b", re.I)


class WorkflowState(TypedDict):
    question: NotRequired[str]
    actor: NotRequired[str]
    plan: NotRequired[DeliveryPlan]
    capacity_plan: NotRequired[CapacityPlan]
    rows: NotRequired[DeliveryRows]
    result: NotRequired[Analysis]
    policy_question: NotRequired[str]
    proposal_id: NotRequired[str]
    approval: NotRequired[SimulationApproval]
    simulation: NotRequired[SimulationResult]
    infrastructure_question: NotRequired[str]
    infrastructure_at: NotRequired[datetime]
    infrastructure_topic: NotRequired[Topic | None]
    infrastructure_evidence: NotRequired[list[Evidence]]
    infrastructure_missing: NotRequired[list[str]]
    diagnosis: NotRequired[Diagnosis]


@dataclass(frozen=True, slots=True)
class WorkflowContext:
    reader: DeliveryReader | None = None
    publish: Callable[[DeliveryStage], None] | None = None
    classifier: IntentClassifier | None = None
    observe_model: Callable[[ModelUsage], None] | None = None
    embeddings: PolicyEmbeddings | None = None
    policy_ranker: PolicyRanker | None = None
    purchases: PurchaseStore | None = None
    simulate: Callable[[Path, SimulationApproval], SimulationResult] = apply_purchase_tool
    publish_purchase: Callable[[PurchaseStage], None] | None = None
    diagnostics: Diagnostics | None = None


def _entry(state: WorkflowState) -> Literal["validate_request", "check_review", "classify_infrastructure"]:
    if "infrastructure_question" in state:
        return "classify_infrastructure"
    return "check_review" if "proposal_id" in state else "validate_request"


def _validate_request(
    state: WorkflowState, runtime: Runtime[WorkflowContext],
) -> dict[str, DeliveryPlan | CapacityPlan | Analysis | str]:
    publish = runtime.context.publish
    assert publish is not None
    question, policy_question = split_policy_question(state["question"])
    if policy_question is not None:
        delivery_scope(policy_question, delivery_principal(state["actor"]))
        if question is None:
            return {"policy_question": policy_question}
    assert question is not None
    if _CAPACITY_REQUEST.search(question) and not recognizes_delivery(question):
        actor = delivery_principal(state["actor"])
        scope = delivery_scope(question, actor)
        dates = explicit_question_dates(question)
        month = requested_months(question.casefold()) if not dates else []
        if dates and dates[0]:
            capacity_plan = CapacityPlan(actor, scope, dates[0], dates[0])
        elif len(month) == 1:
            first = month[0]
            last = first.replace(day=monthrange(first.year, first.month)[1])
            capacity_plan = CapacityPlan(actor, scope, first, last)
        else:
            return {"result": Analysis("clarification", "Which date or month should I check for sort capacity?", [])}
        if policy_question:
            return {"capacity_plan": capacity_plan, "policy_question": policy_question}
        return {"capacity_plan": capacity_plan}
    plan = plan_delivery(question, state["actor"], on_progress=publish)
    if isinstance(plan, Analysis):
        return {"result": plan}
    classify = runtime.context.classifier
    if classify is not None:
        publish("delivery.model_checking")
        try:
            intent, metrics = classify(question)
        except OllamaError:
            publish("delivery.model_fallback")
        else:
            observe_model = runtime.context.observe_model
            if observe_model is not None:
                observe_model({
                    "model": metrics["model"], "input_tokens": metrics["input_tokens"],
                    "output_tokens": metrics["output_tokens"],
                })
            if intent.intent == "clarification":
                publish("delivery.model_clarification")
                return {"result": Analysis(
                    "clarification",
                    "Could you restate the on-time delivery metric and months you want to compare?",
                    [],
                )}
            publish("delivery.model_confirmed")
    publish("delivery.query_validated")
    if policy_question is None:
        return {"plan": plan}
    return {"plan": plan, "policy_question": policy_question}


def _after_validation(state: WorkflowState) -> Literal["read_rows", "read_capacity", "find_policy", "__end__"]:
    if "capacity_plan" in state:
        return "read_capacity"
    if "plan" in state:
        return "read_rows"
    return _after_analysis(state)


def _after_analysis(state: WorkflowState) -> Literal["find_policy", "__end__"]:
    return "find_policy" if "policy_question" in state else END


def _read_rows(state: WorkflowState, runtime: Runtime[WorkflowContext]) -> dict[str, DeliveryRows]:
    rows = read_delivery(state["plan"], runtime.context.reader)
    assert runtime.context.publish is not None
    runtime.context.publish("delivery.query_completed")
    return {"rows": rows}


def _analyze_rows(state: WorkflowState, runtime: Runtime[WorkflowContext]) -> dict[str, Analysis]:
    result = summarize_delivery(state["plan"], state["rows"])
    assert runtime.context.publish is not None
    runtime.context.publish("delivery.analysis_ready")
    return {"result": result}


def _read_capacity(state: WorkflowState, runtime: Runtime[WorkflowContext]) -> dict[str, Analysis]:
    evidence = read_capacity(state["capacity_plan"])
    assert runtime.context.publish is not None
    runtime.context.publish("capacity.query_completed")
    if not evidence.readings:
        return {"result": Analysis(
            "insufficient_evidence", "There are no sort capacity readings for this period and scope.", [], capacity=evidence,
        )}
    summary = "The fixture contains measured sort load and available capacity for the recorded dates below."
    return {"result": Analysis("complete", summary, [], capacity=evidence)}


def _find_policy(state: WorkflowState, runtime: Runtime[WorkflowContext]) -> dict[str, Analysis]:
    publish = runtime.context.publish
    assert publish is not None
    publish("policy.lookup_started")
    question = state["policy_question"]
    existing = state.get("result")
    capacity = existing.capacity if existing else None
    default_date = date.fromisoformat(capacity.readings[0].day) if capacity and len(capacity.readings) == 1 else DEMO_DATE
    finding = lookup_policy(
        question, delivery_principal(state["actor"]), default_date=default_date,
        embeddings=runtime.context.embeddings, ranker=runtime.context.policy_ranker,
    )
    publish("policy.lookup_completed")
    if "result" in state:
        return {"result": replace(state["result"], policy=finding)}
    status = "complete" if finding.citation else "insufficient_evidence"
    summary = "Found an applicable policy clause." if finding.citation else "No applicable policy clause was found."
    return {"result": Analysis(status, summary, [], policy=finding)}


def _check_review(state: WorkflowState, runtime: Runtime[WorkflowContext]) -> dict[str, SimulationApproval]:
    assert runtime.context.purchases is not None
    approval = runtime.context.purchases.prepare_simulation(state["proposal_id"])
    if runtime.context.publish_purchase is not None:
        runtime.context.publish_purchase("purchase.review_checked")
    return {"approval": approval} if approval is not None else {}


def _after_review(state: WorkflowState) -> Literal["simulate_purchase", "__end__"]:
    return "simulate_purchase" if "approval" in state else END


def _simulate_purchase(state: WorkflowState, runtime: Runtime[WorkflowContext]) -> dict[str, SimulationResult]:
    assert runtime.context.purchases is not None
    publish = runtime.context.publish_purchase
    if publish is not None:
        publish("purchase.simulation_started")
    result = runtime.context.simulate(runtime.context.purchases.journal.path, state["approval"])
    if publish is not None:
        publish("purchase.simulation_completed")
    return {"simulation": result}


def _classify_infrastructure(state: WorkflowState) -> dict[str, Topic | None]:
    return {"infrastructure_topic": classify(state["infrastructure_question"])}


def _collect_infrastructure(
    state: WorkflowState, runtime: Runtime[WorkflowContext],
) -> dict[str, list[Evidence] | list[str]]:
    topic = state["infrastructure_topic"]
    if topic is None:
        return {"infrastructure_evidence": [], "infrastructure_missing": []}
    diagnostics = runtime.context.diagnostics
    assert diagnostics is not None
    evidence, missing = diagnostics.collect(topic, state["infrastructure_at"])
    return {"infrastructure_evidence": evidence, "infrastructure_missing": missing}


def _explain_infrastructure(state: WorkflowState) -> dict[str, Diagnosis]:
    return {"diagnosis": explain(
        state["infrastructure_topic"], state["infrastructure_evidence"], state["infrastructure_missing"],
    )}


_GRAPH = (
    StateGraph(WorkflowState, context_schema=WorkflowContext)
    .add_node("validate_request", _validate_request)
    .add_node("read_rows", _read_rows)
    .add_node("analyze_rows", _analyze_rows)
    .add_node("read_capacity", _read_capacity)
    .add_node("find_policy", _find_policy)
    .add_node("check_review", _check_review)
    .add_node("simulate_purchase", _simulate_purchase)
    .add_node("classify_infrastructure", _classify_infrastructure)
    .add_node("collect_infrastructure", _collect_infrastructure)
    .add_node("explain_infrastructure", _explain_infrastructure)
    .add_conditional_edges(START, _entry)
    .add_edge("classify_infrastructure", "collect_infrastructure")
    .add_edge("collect_infrastructure", "explain_infrastructure")
    .add_edge("explain_infrastructure", END)
    .add_conditional_edges("validate_request", _after_validation)
    .add_edge("read_rows", "analyze_rows")
    .add_conditional_edges("analyze_rows", _after_analysis)
    .add_conditional_edges("read_capacity", _after_analysis)
    .add_edge("find_policy", END)
    .add_conditional_edges("check_review", _after_review)
    .add_edge("simulate_purchase", END)
    .compile()
)


def run_delivery_graph(
    question: str,
    actor: str,
    *,
    reader: DeliveryReader | None,
    publish: Callable[[DeliveryStage], None],
    classifier: IntentClassifier | None = None,
    observe_model: Callable[[ModelUsage], None] | None = None,
    embeddings: PolicyEmbeddings | None = None,
    policy_ranker: PolicyRanker | None = None,
) -> Analysis:
    # Disable SDK tracing for this run even if the host has developer tracing enabled.
    with tracing_context(enabled=False):
        state = _GRAPH.invoke(
            {"question": question, "actor": actor},
            config={"recursion_limit": 6},
            context=WorkflowContext(
                reader=reader, publish=publish, classifier=classifier, observe_model=observe_model,
                embeddings=embeddings, policy_ranker=policy_ranker,
            ),
        )
    return state["result"]


def resume_purchase_graph(
    store: PurchaseStore, proposal_id: str, *,
    simulate: Callable[[Path, SimulationApproval], SimulationResult] = apply_purchase_tool,
    publish: Callable[[PurchaseStage], None] | None = None,
) -> SimulationResult | None:
    # A fresh graph segment resumes from the decision already persisted in SQLite.
    with tracing_context(enabled=False):
        state = _GRAPH.invoke(
            {"proposal_id": proposal_id}, config={"recursion_limit": 4},
            context=WorkflowContext(purchases=store, simulate=simulate, publish_purchase=publish),
        )
    return state.get("simulation")


def run_infrastructure_graph(question: str, at: datetime, diagnostics: Diagnostics) -> Diagnosis:
    with tracing_context(enabled=False):
        state = _GRAPH.invoke(
            {"infrastructure_question": question, "infrastructure_at": at},
            config={"recursion_limit": 4},
            context=WorkflowContext(diagnostics=diagnostics),
        )
    return state["diagnosis"]
