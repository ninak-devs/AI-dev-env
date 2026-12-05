"""OpenRouter / OpenAI-compatible LLM wrapper with enforced JSON schema output.

Design notes (Person 1 scope):
- All agent calls are *structured*: the caller passes a Pydantic model and always
  gets back a validated instance of it. Agents never parse free text.
- Responses are cached on disk (``.llm_cache/``) keyed by model + prompts + schema.
  During development this protects the daily DeepSeek budget, and it makes the
  showcase runs reproducible for the demo.
- The API key is validated lazily, at call time, so that the package can be
  imported (and unit-tested) without credentials.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Type, TypeVar

from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

load_dotenv()

# Verify TLS against the operating system's certificate store instead of
# certifi's bundle. Antivirus HTTPS scanning (e.g. AVG Web Shield) and
# corporate proxies re-sign traffic with a root that only the OS trusts; with
# certifi every LLM call then fails with CERTIFICATE_VERIFY_FAILED.
try:
    import truststore

    truststore.inject_into_ssl()
except ImportError:  # pragma: no cover - optional, falls back to certifi
    pass

T = TypeVar("T", bound=BaseModel)

DEFAULT_MODEL = "deepseek/deepseek-v4.1-flash-1017"
DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"
CACHE_DIR = Path(".llm_cache")


class LLMError(RuntimeError):
    """Raised when the LLM cannot be reached or returns unusable output."""


def _strip_markdown_fences(content: str) -> str:
    """Remove ```json ... ``` wrappers that models add even when told not to."""
    text = content.strip()
    if not text.startswith("```"):
        return text
    text = text.split("\n", 1)[-1] if "\n" in text else text[3:]
    if text.rstrip().endswith("```"):
        text = text.rstrip()[: -3]
    return text.strip()


class LLMClient:
    """Thin wrapper around an OpenAI-compatible chat completions endpoint."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        cache_dir: Path | None = None,
        use_cache: bool = True,
        temperature: float = 0.2,
        # Reasoning tokens are billed against this budget too, and a full
        # seven-diagram design is large. 8k truncated the JSON mid-object and
        # the provider returned empty content, so keep this generous.
        max_tokens: int = 32000,
        timeout: float = 120.0,
        max_retries: int = 2,
        reasoning_effort: str | None = None,
    ) -> None:
        self.api_key = api_key or os.getenv("OPENROUTER_API_KEY")
        self.base_url = base_url or os.getenv("OPENROUTER_BASE_URL", DEFAULT_BASE_URL)
        self.model = model or os.getenv("OPENROUTER_MODEL", DEFAULT_MODEL)
        self.cache_dir = Path(cache_dir) if cache_dir else CACHE_DIR
        self.use_cache = use_cache
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout = timeout
        self.max_retries = max_retries
        # DeepSeek V4.1 defaults to "high" reasoning effort, which is slow and
        # token-hungry. "low" is plenty for structured extraction tasks and
        # keeps a demo responsive; override via OPENROUTER_REASONING_EFFORT.
        self.reasoning_effort = reasoning_effort or os.getenv(
            "OPENROUTER_REASONING_EFFORT", "low"
        )
        self._client = None

    # -- internals ---------------------------------------------------------
    def _ensure_client(self):
        if self._client is not None:
            return self._client
        if not self.api_key or "your_key" in self.api_key.lower():
            raise LLMError(
                "OPENROUTER_API_KEY is missing or still set to the placeholder. "
                "Add a real key to your .env file (see .env.example)."
            )
        try:
            from openai import OpenAI
        except ImportError as exc:  # pragma: no cover - dependency issue
            raise LLMError("The 'openai' package is required. Run: pip install openai") from exc
        self._client = OpenAI(
            base_url=self.base_url,
            api_key=self.api_key,
            timeout=self.timeout,
            max_retries=self.max_retries,
        )
        return self._client

    def _cache_path(self, system_prompt: str, user_prompt: str, schema_name: str) -> Path:
        raw = f"{self.model}:{schema_name}:{system_prompt}:{user_prompt}"
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        return self.cache_dir / f"{digest}.json"

    # -- public API --------------------------------------------------------
    def call_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
        use_cache: bool | None = None,
        attempts: int = 2,
    ) -> T:
        """Call the LLM and return a validated ``response_model`` instance.

        Providers occasionally truncate a long JSON stream mid-string. That is
        transient, so a malformed payload is re-requested up to ``attempts``
        times before giving up.
        """
        cache_enabled = self.use_cache if use_cache is None else use_cache
        cache_path = self._cache_path(system_prompt, user_prompt, response_model.__name__)

        if cache_enabled and cache_path.exists():
            try:
                cached = json.loads(cache_path.read_text(encoding="utf-8"))
                return response_model.model_validate(cached)
            except (json.JSONDecodeError, ValidationError):
                cache_path.unlink(missing_ok=True)  # stale/corrupt cache entry

        schema_json = json.dumps(response_model.model_json_schema(), indent=2)
        full_system = (
            f"{system_prompt}\n\n"
            "CRITICAL OUTPUT CONTRACT:\n"
            "Respond with ONLY a single valid JSON object that strictly conforms to "
            "the JSON Schema below. No prose, no markdown fences, no comments.\n"
            f"JSON Schema:\n{schema_json}"
        )

        # Fail fast on a missing key: retrying cannot fix configuration.
        client = self._ensure_client()
        extra_body = {}
        if self.reasoning_effort:
            extra_body["reasoning"] = {"effort": self.reasoning_effort}

        last_error: LLMError | None = None
        for attempt in range(1, max(1, attempts) + 1):
            try:
                response = client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": full_system},
                        {"role": "user", "content": user_prompt},
                    ],
                    temperature=self.temperature,
                    max_tokens=self.max_tokens,
                    response_format={"type": "json_object"},
                    extra_body=extra_body or None,
                )
            except Exception as exc:  # network, auth, rate limit, provider errors
                raise LLMError(
                    f"LLM request failed for model '{self.model}': {exc}"
                ) from exc

            choices = getattr(response, "choices", None)
            if not choices:
                last_error = LLMError("LLM returned an empty response (no choices).")
                continue

            content = (choices[0].message.content or "").strip()
            finish_reason = getattr(choices[0], "finish_reason", None)

            if not content:
                # Usually the token budget was exhausted by reasoning tokens
                # before any JSON was emitted.
                usage = getattr(response, "usage", None)
                last_error = LLMError(
                    "LLM returned empty content "
                    f"(finish_reason={finish_reason}, usage={usage}). "
                    "If finish_reason is 'length', raise max_tokens."
                )
                continue

            payload = _strip_markdown_fences(content)
            try:
                parsed = json.loads(payload)
            except json.JSONDecodeError as exc:
                # Truncated output is expensive to debug, so keep the evidence.
                debug_path = Path("debug")
                debug_path.mkdir(exist_ok=True)
                dump = debug_path / (
                    f"bad_json_{response_model.__name__}_attempt{attempt}.txt"
                )
                dump.write_text(content, encoding="utf-8")
                last_error = LLMError(
                    f"LLM did not return parseable JSON: {exc} "
                    f"(finish_reason={finish_reason}, chars={len(content)}, "
                    f"raw saved to {dump})"
                )
                continue

            try:
                validated = response_model.model_validate(parsed)
            except ValidationError as exc:
                last_error = LLMError(
                    f"LLM output did not match schema "
                    f"'{response_model.__name__}': {exc}"
                )
                continue

            if cache_enabled:
                self.cache_dir.mkdir(parents=True, exist_ok=True)
                cache_path.write_text(
                    json.dumps(
                        validated.model_dump(mode="json"),
                        indent=2,
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )
            return validated

        assert last_error is not None  # loop always sets it before falling through
        raise last_error