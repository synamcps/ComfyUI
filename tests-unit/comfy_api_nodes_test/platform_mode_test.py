import os

import pytest

from comfy_api_nodes.util import platform_mode as pm


@pytest.fixture(autouse=True)
def _clear_env(monkeypatch):
    monkeypatch.delenv("LLM_GATEWAY_URL", raising=False)
    monkeypatch.delenv("LLM_GATEWAY_TOKEN", raising=False)
    pm._response_cache.clear()
    yield
    pm._response_cache.clear()


def test_platform_mode_off_by_default():
    assert pm.platform_mode_enabled() is False
    pm.assert_url_allowed("https://api.comfy.org/proxy/x")


def test_blocks_comfy_org_when_enabled(monkeypatch):
    monkeypatch.setenv("LLM_GATEWAY_URL", "http://llm.example:8090")
    assert pm.platform_mode_enabled() is True
    with pytest.raises(RuntimeError, match="Blocked request"):
        pm.assert_url_allowed("https://api.comfy.org/proxy/openai/v1/chat/completions")


def test_maps_chat_and_rejects_kling(monkeypatch):
    monkeypatch.setenv("LLM_GATEWAY_URL", "http://llm.example:8090")
    assert pm.map_relative_path_for_gateway("/proxy/openai/v1/chat/completions") == "/v1/chat/completions"
    assert pm.map_relative_path_for_gateway("/proxy/openai/v1/embeddings") == "/v1/embeddings"
    assert pm.map_relative_path_for_gateway("/proxy/openai/v1/responses") == "/v1/chat/completions"
    assert pm.map_relative_path_for_gateway("/proxy/kling/v1/videos/text2video") is None
    assert pm.map_relative_path_for_gateway("/proxy/bfl/v1/flux") is None


def test_upload_auth_header(monkeypatch):
    monkeypatch.setenv("LLM_GATEWAY_URL", "http://llm.example:8090")
    monkeypatch.setenv("LLM_GATEWAY_TOKEN", "tok")
    assert pm.platform_auth_header() == {"Authorization": "Bearer tok"}


def test_chat_to_responses_roundtrip():
    adapted = pm.chat_completion_to_responses(
        {
            "id": "chatcmpl-1",
            "created": 1,
            "choices": [{"message": {"role": "assistant", "content": "hello"}}],
        }
    )
    assert adapted["status"] == "completed"
    assert adapted["output"][0]["content"][0]["text"] == "hello"
    assert pm.get_cached_adapted_response("chatcmpl-1")["id"] == "chatcmpl-1"


def test_responses_body_to_chat_text():
    body = pm.responses_body_to_chat(
        {
            "input": [
                {
                    "role": "user",
                    "content": [{"type": "input_text", "text": "hi"}],
                }
            ]
        }
    )
    assert body["model"] == "default"
    assert body["messages"][0]["content"] == "hi"
