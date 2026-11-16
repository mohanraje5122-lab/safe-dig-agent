"""Azure OpenAI access.

The client is rebuilt from the database whenever settings change, so an
administrator can rotate the key in the UI without restarting anything.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from openai import AzureOpenAI

from app.repositories.stores import Repositories

SECRET_NAME = "azure_openai_api_key"


@dataclass
class ChatReply:
    message: Any
    tokens: int


class LlmGateway:
    def __init__(self, repos: Repositories):
        self._repos = repos
        self._client: AzureOpenAI | None = None
        self._fingerprint: tuple | None = None

    @property
    def settings(self) -> dict:
        return self._repos.settings.get("ai_settings")

    def _resolve(self) -> AzureOpenAI | None:
        config = self.settings
        key = self._repos.secrets.get(SECRET_NAME)
        if not (config.get("enabled") and config.get("endpoint") and key):
            self._client, self._fingerprint = None, None
            return None
        fingerprint = (config["endpoint"], config["api_version"], key)
        if fingerprint != self._fingerprint:
            self._client = AzureOpenAI(azure_endpoint=config["endpoint"], api_key=key, api_version=config["api_version"], max_retries=3, timeout=120)
            self._fingerprint = fingerprint
        return self._client

    @property
    def available(self) -> bool:
        return self._resolve() is not None

    def chat(self, messages: list[dict], tools: list[dict] | None = None, json_mode: bool = False) -> ChatReply:
        client = self._resolve()
        if client is None:
            raise RuntimeError("Azure OpenAI is not configured.")
        kwargs: dict[str, Any] = {"model": self.settings["deployment"], "messages": messages, "temperature": 0}
        if tools:
            kwargs["tools"] = tools
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        response = client.chat.completions.create(**kwargs)
        return ChatReply(response.choices[0].message, response.usage.total_tokens if response.usage else 0)

    def ask_json(self, system: str, user: Any) -> tuple[dict, int]:
        reply = self.chat([{"role": "system", "content": system}, {"role": "user", "content": user}], json_mode=True)
        return json.loads(reply.message.content), reply.tokens


def image_part(image_base64: str, detail: str = "high") -> dict:
    return {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_base64}", "detail": detail}}
