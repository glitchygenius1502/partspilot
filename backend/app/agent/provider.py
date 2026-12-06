"""LLM provider: Gemini with a model fallback chain, per-model thinking, timeouts and a circuit breaker.

The API's own deadline can't go below 10 s, so the per-attempt budget (default 8 s to the first
chunk) is enforced here. A model that keeps failing is skipped for a minute instead of costing
every turn its timeout.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Protocol

from google import genai
from google.genai import errors, types

from app.config import Settings

# Measured on our key: these levels keep tool-call steps around 1.5–2.5 s.
THINKING = {
    "gemini-4-hydrogen": types.ThinkingLevel.LOW,
    "gemini-3.5-flash-lite": types.ThinkingLevel.MINIMAL,
}
COOLDOWN_S = 60.0
STEP_TOTAL_S = 20.0
CONCURRENCY = asyncio.Semaphore(6)  # across all sessions: protects the shared quota

log = logging.getLogger("partspilot.agent")


class ModelFailed(Exception):
    def __init__(self, model: str, reason: str) -> None:
        super().__init__(f"{model}: {reason}")
        self.model, self.reason = model, reason


@dataclass
class StepOutput:
    model: str
    parts: list[types.Part]
    calls: list[tuple[str, dict[str, Any]]]
    text: str


class Provider(Protocol):
    def available(self) -> list[str]: ...

    def step(
        self, model: str, system: str, contents: list[types.Content], tools: list[dict[str, Any]]
    ) -> AsyncIterator[str | StepOutput]: ...


@dataclass
class GeminiProvider:
    settings: Settings
    _client: genai.Client | None = None
    _failures: dict[str, list[float]] = field(default_factory=dict)

    @property
    def client(self) -> genai.Client:
        if self._client is None:
            self._client = genai.Client(
                api_key=self.settings.gemini_api_key.get_secret_value(),
                http_options=types.HttpOptions(
                    timeout=10_000, retry_options=types.HttpRetryOptions(attempts=1)
                ),
            )
        return self._client

    def available(self) -> list[str]:
        if not self.settings.llm_enabled:
            return []
        now = time.monotonic()
        return [m for m in self.settings.llm_models if not self._cooling(m, now)]

    def _cooling(self, model: str, now: float) -> bool:
        recent = [t for t in self._failures.get(model, []) if now - t < COOLDOWN_S]
        self._failures[model] = recent
        return len(recent) >= 2

    def _failed(self, model: str) -> None:
        self._failures.setdefault(model, []).append(time.monotonic())

    async def step(
        self, model: str, system: str, contents: list[types.Content], tools: list[dict[str, Any]]
    ) -> AsyncIterator[str | StepOutput]:
        config = types.GenerateContentConfig(
            system_instruction=system,
            tools=[types.Tool(function_declarations=[types.FunctionDeclaration(**t) for t in tools])],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            temperature=0.3,
            max_output_tokens=900,
            thinking_config=types.ThinkingConfig(thinking_level=THINKING[model])
            if model in THINKING
            else None,
        )
        parts: list[types.Part] = []
        budget = self.settings.llm_attempt_timeout_s
        try:
            async with CONCURRENCY, asyncio.timeout(STEP_TOTAL_S):
                stream = await asyncio.wait_for(
                    self.client.aio.models.generate_content_stream(
                        model=model, contents=contents, config=config
                    ),
                    timeout=budget,
                )
                iterator = stream.__aiter__()
                first = True
                while True:
                    try:
                        chunk = await (
                            asyncio.wait_for(iterator.__anext__(), timeout=budget)
                            if first
                            else iterator.__anext__()
                        )
                    except StopAsyncIteration:
                        break
                    first = False
                    candidate = chunk.candidates[0] if chunk.candidates else None
                    for part in (candidate.content.parts or []) if candidate and candidate.content else []:
                        parts.append(part)
                        if part.text and not part.thought:
                            yield part.text
        except TimeoutError as exc:
            self._failed(model)
            raise ModelFailed(model, "didn't answer in time") from exc
        except errors.APIError as exc:
            self._failed(model)
            log.warning("model %s failed: %s %s", model, exc.code, (exc.message or "")[:300])
            reason = {
                429: "is out of quota",
                503: "is busy right now",
                500: "had a server error",
                504: "didn't answer in time",
            }.get(exc.code or 0, f"returned error {exc.code}")
            raise ModelFailed(model, reason) from exc
        except (OSError, ValueError) as exc:  # network trouble, malformed stream
            self._failed(model)
            raise ModelFailed(model, f"couldn't be reached ({type(exc).__name__})") from exc
        calls = [
            (p.function_call.name or "", dict(p.function_call.args or {})) for p in parts if p.function_call
        ]
        if not parts:
            self._failed(model)
            raise ModelFailed(model, "sent an empty reply")
        self._failures.pop(model, None)
        yield StepOutput(
            model=model,
            parts=parts,
            calls=calls,
            text="".join(p.text for p in parts if p.text and not p.thought),
        )
