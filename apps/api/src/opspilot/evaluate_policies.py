"""Evaluate citation accuracy, abstentions, and scoped semantic recall."""

import argparse
import json
import os
from datetime import date
from importlib.resources import files
from pathlib import Path

from .delivery import delivery_principal
from .policies import citation_key, lookup_policy, ranked_policy_candidates


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("fixture", "semantic", "pgvector"), default="semantic")
    dataset = parser.add_mutually_exclusive_group()
    dataset.add_argument("--expanded", action="store_true", help="include the twelve multi-section development cases")
    dataset.add_argument("--holdout", action="store_true", help="evaluate the original holdout")
    dataset.add_argument("--fresh-holdout", action="store_true", help="evaluate the separate clause-selection holdout")
    args = parser.parse_args()
    embeddings = None
    ranker = None
    if args.mode != "fixture":
        from .policy_embeddings import PolicyEmbedder

        model = Path(os.environ.get("OPSPILOT_BGE_DIR", ".opspilot-runtime/bge-small-en-v1.5"))
        embeddings = PolicyEmbedder(model)
    if args.mode == "pgvector":
        from .postgres_policies import PostgresPolicyRanker
        from .postgres_store import PostgresSettings

        ranker = PostgresPolicyRanker(PostgresSettings.from_env())

    directory = files("opspilot").joinpath("data")
    dataset_name = "policy_evaluation_holdout_v1" if args.holdout else "policy_evaluation_v1"
    if args.fresh_holdout:
        dataset_name = "policy_evaluation_holdout_v2"
    cases = json.loads(directory.joinpath(dataset_name + ".json").read_text(encoding="utf-8"))
    if args.expanded:
        dataset_name = "policy_evaluation_expanded_v1"
        cases.extend(json.loads(directory.joinpath(dataset_name + ".json").read_text(encoding="utf-8")))
    positive_cases = correct_citations = correct_abstentions = returned_citations = hits_at_five = 0
    mismatches = []
    for case in cases:
        as_of = date.fromisoformat(case["as_of"]) if case["as_of"] else None
        principal = delivery_principal(case["actor"])
        result = lookup_policy(case["question"], principal, as_of=as_of, embeddings=embeddings, ranker=ranker)
        actual = list(citation_key(result.citation)) if result.citation else None
        expected = case["expected"]
        returned_citations += actual is not None
        if expected is not None:
            positive_cases += 1
            correct_citations += actual == expected
            if embeddings is not None:
                candidates = ranked_policy_candidates(case["question"], principal, embeddings, as_of=as_of, ranker=ranker)
                hits_at_five += tuple(expected) in {citation_key(candidate) for candidate in candidates}
        else:
            correct_abstentions += actual is None
        if actual != expected:
            mismatches.append({"id": case["id"], "expected": expected, "actual": actual})

    report = {
        "dataset": dataset_name,
        "mode": args.mode,
        "expected_citations": positive_cases,
        "correct_citations": correct_citations,
        "expected_abstentions": len(cases) - positive_cases,
        "correct_abstentions": correct_abstentions,
        "returned_citations": returned_citations,
        "citation_precision": correct_citations / returned_citations if returned_citations else None,
        "mismatches": mismatches,
    }
    if embeddings is not None:
        report["semantic_hits_at_5"] = hits_at_five
        report["semantic_recall_at_5"] = hits_at_five / positive_cases if positive_cases else None
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
