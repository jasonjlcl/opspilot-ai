"""Compare the direct and graph delivery paths on the supported fixture cases."""

import json
from typing import Protocol
from functools import partial
from importlib.resources import files
from statistics import median
from time import perf_counter

from .delivery import Analysis, DeliveryStage, ScopeDenied, analyze_delivery
from .delivery_graph import run_delivery_graph
from .delivery_store import DeliveryReader, DeliveryRows, Principal, delivery_cohorts
from .fixtures import DATASET, Hub


class DeliveryAnalyzer(Protocol):
    def __call__(self, question: str, actor: str, *, reader: DeliveryReader) -> Analysis: ...


def _observed(result: Analysis) -> dict:
    contribution = result.contribution
    return {
        "status": result.status,
        "observations": [[row.month, row.on_time, row.eligible, row.rate_percent] for row in result.observations],
        "change_pp": result.change_pp,
        "contribution": [
            contribution.hub, contribution.additional_late, contribution.network_additional_late,
        ] if contribution else None,
        "scope": list(result.evidence.scope) if result.evidence else [],
        "cohorts": sorted(
            [row.month, row.hub, row.on_time, row.eligible] for row in result.evidence.grouped_rows
        ) if result.evidence else [],
    }


def _grade(case: dict, analyze: DeliveryAnalyzer) -> tuple[list[str], float]:
    reads = 0

    def read(principal: Principal, months: tuple[str, str], hubs: tuple[Hub, ...]) -> DeliveryRows:
        nonlocal reads
        reads += 1
        return delivery_cohorts(principal, months, hubs)

    started = perf_counter()
    try:
        result = _observed(analyze(case["question"], case["actor"], reader=read))
    except ScopeDenied:
        result = {"status": "scope_denied"}
    elapsed_ms = (perf_counter() - started) * 1000
    checks = set(case) - {"id", "actor", "question", "sql"}
    failed = [field for field in sorted(checks) if field not in result or case[field] != result[field]]
    if reads != int(case.get("sql", True)):
        failed.append("query_count")
    return failed, elapsed_ms


def _ignore_progress(_event: DeliveryStage) -> None:
    pass


def main() -> None:
    source = files("opspilot").joinpath("data", "delivery_evaluation_v1.json")
    cases = json.loads(source.read_bytes())
    outcome = {}
    for mode, analyze in (
        ("direct", analyze_delivery),
        ("graph", partial(run_delivery_graph, publish=_ignore_progress)),
    ):
        failures = {}
        timings = []
        for case in cases:
            failed, elapsed_ms = _grade(case, analyze)
            if failed:
                failures[case["id"]] = failed
            timings.append(elapsed_ms)
        outcome[mode] = {
            "passed": len(cases) - len(failures),
            "total": len(cases),
            "failed_checks": failures,
            "median_ms": round(median(timings), 2),
        }
    print(json.dumps({"evaluation": "delivery_evaluation_v1", "fixture": DATASET, "modes": outcome}, indent=2))
    if any(metrics["failed_checks"] for metrics in outcome.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
