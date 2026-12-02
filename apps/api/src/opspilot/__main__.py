"""Run the default fixture case with only the Python standard library."""

from dataclasses import asdict
import json

from .delivery import DEMO_QUESTION, analyze_delivery

print(json.dumps(asdict(analyze_delivery(DEMO_QUESTION)), indent=2))
