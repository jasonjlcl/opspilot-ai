import json
from unittest.mock import MagicMock

import pytest

from opspilot import ollama, ollama_smoke
from opspilot.delivery import DEMO_QUESTION


@pytest.fixture
def local_chat(monkeypatch):
    connect = MagicMock()
    response = connect.return_value.getresponse.return_value.__enter__.return_value
    response.status = 200
    monkeypatch.setattr(ollama, "HTTPConnection", connect)
    return connect, response


def reply(content):
    return json.dumps({
        "model": "qwen3:4b",
        "done": True,
        "message": {"role": "assistant", "content": content},
        "total_duration": 100_000_000,
        "load_duration": 50_000_000,
        "prompt_eval_count": 120,
        "eval_count": 8,
    }).encode()


@pytest.mark.parametrize("cpu_only", [False, True])
def test_model_smoke_requests_structured_loopback_and_reports_measurements(local_chat, cpu_only):
    connect, response = local_chat
    response.read.return_value = reply('{"intent":"delivery_comparison"}')

    result = ollama_smoke.measure_model(12345, cpu_only=cpu_only)

    connect.assert_called_once_with("127.0.0.1", port=12345, timeout=20)
    connect.return_value.close.assert_called_once()
    request = connect.return_value.request.call_args
    assert request.args == ("POST", "/api/chat")
    body = json.loads(request.kwargs["body"])
    assert body["messages"][-1]["content"] == DEMO_QUESTION
    assert body["format"]["additionalProperties"] is False
    assert body["stream"] is False
    assert body["options"].get("num_gpu") == (0 if cpu_only else None)
    assert result["intent"] == "delivery_comparison"
    assert (result["ollama_load_ms"], result["input_tokens"], result["output_tokens"]) == (50.0, 120, 8)


def test_model_smoke_rejects_extra_model_fields(local_chat):
    _, response = local_chat
    response.read.return_value = reply('{"intent":"delivery_comparison","unexpected":"extra field"}')

    with pytest.raises(ollama.OllamaError, match="invalid structured response"):
        ollama_smoke.measure_model()


def test_model_smoke_handles_timeout_without_exposing_provider_text(local_chat):
    connect, _ = local_chat
    connect.return_value.getresponse.side_effect = TimeoutError("private provider detail")

    with pytest.raises(ollama.OllamaError, match="unavailable or timed out") as failure:
        ollama_smoke.measure_model()
    assert "private" not in str(failure.value)
    connect.return_value.close.assert_called_once()
