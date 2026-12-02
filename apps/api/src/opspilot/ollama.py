"""Structured delivery intent using the local Ollama runtime."""

import json
from http.client import HTTPConnection, HTTPException
from time import perf_counter
from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, ConfigDict, NonNegativeInt, StringConstraints, ValidationError

MODEL = "qwen3:4b"
_REPLY_LIMIT = 64 * 1024


class OllamaError(Exception):
    """Local inference was unavailable or failed its response contract."""


class DeliveryIntent(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    intent: Literal["delivery_comparison", "clarification"]


class ModelUsage(TypedDict):
    model: str
    input_tokens: int
    output_tokens: int


class OllamaMeasurements(ModelUsage):
    intent: Literal["delivery_comparison", "clarification"]
    round_trip_ms: float
    ollama_total_ms: float
    ollama_load_ms: float


class _AssistantMessage(BaseModel):
    role: Literal["assistant"]
    content: Annotated[str, StringConstraints(min_length=1, max_length=512)]


class _ChatReply(BaseModel):
    model_config = ConfigDict(strict=True)
    model: Literal["qwen3:4b"]
    done: Literal[True]
    message: _AssistantMessage
    total_duration: NonNegativeInt
    load_duration: NonNegativeInt
    prompt_eval_count: NonNegativeInt
    eval_count: NonNegativeInt


def classify_delivery(
    question: str, port: int = 11434, *, cpu_only: bool = False,
) -> tuple[DeliveryIntent, OllamaMeasurements]:
    schema = DeliveryIntent.model_json_schema()
    instructions = (
        "Classify one synthetic logistics question. Choose delivery_comparison when the "
        "question names on-time delivery and a period. Relative dates such as last month "
        "are valid periods. Asking why performance dropped implies a comparison with the "
        "prior period. Example: 'Why was delivery punctuality worse last month?' maps "
        "to delivery_comparison. If either the metric or period is missing, choose "
        "clarification. Example: 'Why did it drop?' maps to clarification. "
        "Return only JSON matching this schema: "
        + json.dumps(schema)
    )
    options = {"temperature": 0, "seed": 42, "num_ctx": 4096, "num_predict": 64}
    if cpu_only:
        options["num_gpu"] = 0
    body = json.dumps({
        "model": MODEL,
        "messages": [
            {"role": "system", "content": instructions},
            {"role": "user", "content": question},
        ],
        "format": schema,
        "stream": False,
        "think": False,
        "keep_alive": "1m",
        "options": options,
    })
    # A direct loopback connection does not inherit proxy settings or follow redirects.
    connection = HTTPConnection("127.0.0.1", port=port, timeout=20)
    started = perf_counter()
    try:
        connection.request("POST", "/api/chat", body=body, headers={"Content-Type": "application/json"})
        with connection.getresponse() as response:
            if response.status != 200:
                raise OllamaError(f"The local Ollama API returned HTTP {response.status}.")
            payload = response.read(_REPLY_LIMIT + 1)
    except (OSError, HTTPException):
        raise OllamaError("The local Ollama API was unavailable or timed out.") from None
    finally:
        connection.close()
    elapsed = perf_counter() - started
    if len(payload) > _REPLY_LIMIT:
        raise OllamaError("The local model response exceeded the size limit.")
    try:
        reply = _ChatReply.model_validate_json(payload)
        intent = DeliveryIntent.model_validate_json(reply.message.content)
    except ValidationError:
        raise OllamaError("The local model returned an invalid structured response.") from None
    return intent, {
        "model": reply.model,
        "intent": intent.intent,
        "round_trip_ms": round(elapsed * 1000, 1),
        "ollama_total_ms": round(reply.total_duration / 1_000_000, 1),
        "ollama_load_ms": round(reply.load_duration / 1_000_000, 1),
        "input_tokens": reply.prompt_eval_count,
        "output_tokens": reply.eval_count,
    }
