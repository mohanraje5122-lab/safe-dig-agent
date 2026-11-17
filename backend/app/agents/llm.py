"""LLM access for the agents: Azure OpenAI, or any OpenAI-compatible endpoint
(Groq, OpenRouter, OpenAI, Ollama, LM Studio and similar).

The client is rebuilt from the database whenever settings change, so an
administrator can switch provider or rotate the key in the UI without restarting.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from openai import AzureOpenAI, OpenAI

from app.repositories.stores import Repositories

# The name is historical; it holds the key for whichever provider is selected.
SECRET_NAME = "azure_openai_api_key"
AZURE = "AZURE"
OPENAI_COMPATIBLE = "OPENAI_COMPATIBLE"


@dataclass
class ChatReply:
    message: Any
    tokens: int


def provider_of(config: dict) -> str:
    """Settings saved before the provider choice existed were always Azure."""
    return config.get("provider") or AZURE


def base_url(endpoint: str) -> str:
    """Accept the base URL with or without a pasted /chat/completions on the end."""
    url = endpoint.strip().rstrip("/")
    for suffix in ("/chat/completions", "/completions"):
        if url.endswith(suffix):
            url = url[: -len(suffix)].rstrip("/")
    return url


def build_client(config: dict, key: str) -> AzureOpenAI | OpenAI:
    if provider_of(config) == AZURE:
        return AzureOpenAI(azure_endpoint=config["endpoint"], api_key=key, api_version=config["api_version"], max_retries=3, timeout=120)
    return OpenAI(base_url=base_url(config["endpoint"]), api_key=key, max_retries=3, timeout=120)


class LlmGateway:
    def __init__(self, repos: Repositories):
        self._repos = repos
        self._client: AzureOpenAI | OpenAI | None = None
        self._fingerprint: tuple | None = None

    @property
    def settings(self) -> dict:
        return self._repos.settings.get("ai_settings")

    def _resolve(self) -> AzureOpenAI | OpenAI | None:
        config = self.settings
        key = self._repos.secrets.get(SECRET_NAME)
        if not (config.get("enabled") and config.get("endpoint") and key):
            self._client, self._fingerprint = None, None
            return None
        fingerprint = (provider_of(config), config["endpoint"], config.get("api_version"), key)
        if fingerprint != self._fingerprint:
            self._client = build_client(config, key)
            self._fingerprint = fingerprint
        return self._client

    @property
    def available(self) -> bool:
        return self._resolve() is not None

    @property
    def can_see_images(self) -> bool:
        """False for text-only models; map questions then stay with the colour scan."""
        return self.available and self.settings.get("supports_images", True)

    def _prepare(self, messages: list[dict]) -> list[dict]:
        images = self.settings.get("supports_images", True)
        keep_detail = provider_of(self.settings) == AZURE
        prepared = []
        for message in messages:
            content = message.get("content")
            if isinstance(content, list):
                parts = []
                for part in content:
                    if part.get("type") == "image_url":
                        if not images:
                            continue
                        if not keep_detail:  # not every provider accepts "detail"
                            part = {"type": "image_url", "image_url": {"url": part["image_url"]["url"]}}
                    parts.append(part)
                message = {**message, "content": parts}
            prepared.append(message)
        return prepared

    def chat(self, messages: list[dict], tools: list[dict] | None = None, json_mode: bool = False) -> ChatReply:
        client = self._resolve()
        if client is None:
            raise RuntimeError("The AI model is not configured.")
        kwargs: dict[str, Any] = {"model": self.settings["deployment"], "messages": self._prepare(messages), "temperature": 0}
        if tools:
            kwargs["tools"] = tools
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        response = client.chat.completions.create(**kwargs)
        return ChatReply(response.choices[0].message, response.usage.total_tokens if response.usage else 0)

    def ask_json(self, system: str, user: Any) -> tuple[dict, int]:
        reply = self.chat([{"role": "system", "content": system}, {"role": "user", "content": user}], json_mode=True)
        return json.loads(reply.message.content), reply.tokens


def assistant_turn(message: Any) -> dict:
    """The model's reply as a message to send back, without provider-only fields
    (such as Groq's "reasoning") that other providers reject."""
    turn: dict[str, Any] = {"role": "assistant", "content": message.content or ""}
    if message.tool_calls:
        turn["tool_calls"] = [{"id": c.id, "type": "function", "function": {"name": c.function.name, "arguments": c.function.arguments}} for c in message.tool_calls]
    return turn


def image_part(image_base64: str, detail: str = "high") -> dict:
    return {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_base64}", "detail": detail}}
