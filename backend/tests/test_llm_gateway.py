"""The gateway must reach Azure OpenAI and any OpenAI-compatible endpoint."""
from types import SimpleNamespace

from openai import AzureOpenAI, OpenAI

from app.agents.llm import LlmGateway, assistant_turn, base_url, build_client, image_part


def _gateway(**settings):
    config = {"enabled": True, "endpoint": "https://api.groq.com/openai/v1", "deployment": "m", "api_version": "v", **settings}
    repos = SimpleNamespace(settings=SimpleNamespace(get=lambda _key: config), secrets=SimpleNamespace(get=lambda _name: "key"))
    return LlmGateway(repos)


def test_openai_compatible_calls_the_base_url_directly():
    client = build_client({"provider": "OPENAI_COMPATIBLE", "endpoint": "https://api.groq.com/openai/v1/"}, "key")
    assert isinstance(client, OpenAI) and not isinstance(client, AzureOpenAI)
    assert str(client.base_url) == "https://api.groq.com/openai/v1/"


def test_settings_saved_before_the_choice_still_use_azure():
    client = build_client({"endpoint": "https://x.openai.azure.com/", "api_version": "2024-02-15-preview"}, "key")
    assert isinstance(client, AzureOpenAI)


def test_a_pasted_chat_completions_url_is_trimmed():
    assert base_url("https://openrouter.ai/api/v1/chat/completions") == "https://openrouter.ai/api/v1"


def test_images_are_dropped_for_text_only_models():
    gateway = _gateway(provider="OPENAI_COMPATIBLE", supports_images=False)
    prepared = gateway._prepare([{"role": "user", "content": [{"type": "text", "text": "hi"}, image_part("abc")]}])
    assert prepared[0]["content"] == [{"type": "text", "text": "hi"}]
    assert not gateway.can_see_images


def test_detail_is_kept_only_for_azure():
    message = [{"role": "user", "content": [image_part("abc", "low")]}]
    assert "detail" not in _gateway(provider="OPENAI_COMPATIBLE")._prepare(message)[0]["content"][0]["image_url"]
    assert _gateway(provider="AZURE")._prepare(message)[0]["content"][0]["image_url"]["detail"] == "low"


def test_assistant_turn_drops_provider_only_fields():
    call = SimpleNamespace(id="1", function=SimpleNamespace(name="zoom_map_region", arguments="{}"))
    message = SimpleNamespace(content=None, tool_calls=[call], reasoning="thinking")
    assert assistant_turn(message) == {"role": "assistant", "content": "", "tool_calls": [{"id": "1", "type": "function", "function": {"name": "zoom_map_region", "arguments": "{}"}}]}
