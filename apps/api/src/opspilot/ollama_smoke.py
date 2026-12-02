"""Measure one structured classification against the local Ollama runtime."""

import argparse
import json

from .delivery import DEMO_QUESTION
from .ollama import OllamaError, classify_delivery


def measure_model(port: int = 11434, *, cpu_only: bool = False) -> dict[str, str | int | float]:
    intent, measurements = classify_delivery(DEMO_QUESTION, port, cpu_only=cpu_only)
    if intent.intent != "delivery_comparison":
        raise OllamaError("The local model did not identify the reference delivery question.")
    return measurements


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=11434, help="loopback port used by Ollama")
    parser.add_argument("--cpu", action="store_true", help="run without GPU offload")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be a valid TCP port")
    try:
        print(json.dumps(measure_model(args.port, cpu_only=args.cpu), indent=2))
    except OllamaError as exc:
        raise SystemExit(str(exc)) from None


if __name__ == "__main__":
    main()
