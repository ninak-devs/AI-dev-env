"""Tests for LLMClient retry and failure handling (no network calls)."""

import json
from types import SimpleNamespace

import pytest

from src.core.llm import LLMClient, LLMError
from src.core.state import UMLDiagrams


class _FakeCompletions:
    """Yields queued payloads, mimicking client.chat.completions.create."""

    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.calls = 0

    def create(self, **kwargs):
        self.calls += 1
        payload = self.payloads.pop(0)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content=payload[0]),
                    finish_reason=payload[1],
                )
            ],
            usage=None,
        )


def _client_with(payloads) -> tuple[LLMClient, _FakeCompletions]:
    client = LLMClient(api_key="test-key", use_cache=False)
    fake = _FakeCompletions(payloads)
    client._client = SimpleNamespace(chat=SimpleNamespace(completions=fake))
    return client, fake


def _valid_payload() -> str:
    return json.dumps({"use_case_diagram": "flowchart LR"})


def test_truncated_json_is_retried_and_succeeds(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    client, fake = _client_with(
        [
            ('{"use_case_diagram": "flowchart LR', "length"),  # truncated
            (_valid_payload(), "stop"),
        ]
    )
    result = client.call_structured("sys", "user", UMLDiagrams, attempts=2)
    assert fake.calls == 2
    assert result.use_case_diagram == "flowchart LR"
    # Evidence of the bad attempt must be kept for debugging.
    assert (tmp_path / "debug").exists()


def test_all_attempts_truncated_raises_with_diagnostics(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    client, fake = _client_with([("{\"a\": ", "length"), ("{\"b\": ", "length")])
    with pytest.raises(LLMError) as excinfo:
        client.call_structured("sys", "user", UMLDiagrams, attempts=2)
    assert fake.calls == 2
    message = str(excinfo.value)
    assert "finish_reason=length" in message
    assert "raw saved to" in message


def test_empty_content_mentions_finish_reason(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    client, _ = _client_with([("", "length")])
    with pytest.raises(LLMError) as excinfo:
        client.call_structured("sys", "user", UMLDiagrams, attempts=1)
    assert "finish_reason=length" in str(excinfo.value)
    assert "raise max_tokens" in str(excinfo.value)


def test_markdown_fences_are_stripped(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    fenced = "```json\n" + _valid_payload() + "\n```"
    client, _ = _client_with([(fenced, "stop")])
    result = client.call_structured("sys", "user", UMLDiagrams)
    assert result.use_case_diagram == "flowchart LR"


def test_missing_api_key_fails_fast(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    client = LLMClient(api_key=None, use_cache=False)
    client.api_key = None
    with pytest.raises(LLMError) as excinfo:
        client.call_structured("sys", "user", UMLDiagrams)
    assert "OPENROUTER_API_KEY" in str(excinfo.value)


def test_cache_roundtrip_avoids_a_second_call(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    client, fake = _client_with([(_valid_payload(), "stop")])
    client.use_cache = True
    first = client.call_structured("sys", "cached-user", UMLDiagrams)
    assert fake.calls == 1

    second = client.call_structured("sys", "cached-user", UMLDiagrams)
    assert fake.calls == 1  # served from disk
    assert first.use_case_diagram == second.use_case_diagram