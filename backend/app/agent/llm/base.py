"""Provider-neutral LLM interface. GeminiProvider (M6) is the default implementation.

Engines never depend on a provider: the agent loop talks to `LLMProvider`, and every number the
model reports comes from a tool result, never from the model itself.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field


class ToolSpec(BaseModel):
    name: str
    description: str
    parameters: dict[str, Any] = Field(description="JSON Schema for the arguments")


class ToolCall(BaseModel):
    id: str
    name: str
    arguments: dict[str, Any]


class ChatMessage(BaseModel):
    role: Literal["user", "assistant", "tool"]
    text: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)
    tool_call_id: str | None = None
    tool_name: str | None = None
    tool_result: dict[str, Any] | None = None


class ChatChunk(BaseModel):
    kind: Literal["text", "tool_call", "done", "error"]
    text: str = ""
    tool_call: ToolCall | None = None
    model: str | None = None
    error: str | None = None


class LLMProvider(Protocol):
    name: str

    def available(self) -> bool: ...

    def chat_stream(
        self, system: str, messages: list[ChatMessage], tools: list[ToolSpec]
    ) -> AsyncIterator[ChatChunk]: ...
