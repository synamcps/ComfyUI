"""iCerberus platform mode for ComfyUI API nodes.

When ``LLM_GATEWAY_URL`` is set (Control Plane injects it into Docker agents),
ComfyUI must not contact api.comfy.org. Text/embedding traffic goes to the
LLM Gateway; file uploads land on the Syna S3 mount under the output directory.
"""

from __future__ import annotations

import os
from urllib.parse import urlparse


def platform_mode_enabled() -> bool:
    return bool((os.environ.get("LLM_GATEWAY_URL") or "").strip())


def llm_gateway_url() -> str:
    return (os.environ.get("LLM_GATEWAY_URL") or "").strip().rstrip("/")


def llm_gateway_token() -> str | None:
    token = (os.environ.get("LLM_GATEWAY_TOKEN") or "").strip()
    return token or None


def is_comfy_org_host(host: str | None) -> bool:
    if not host:
        return False
    h = host.lower().rstrip(".")
    return h == "comfy.org" or h.endswith(".comfy.org")


def assert_url_allowed(url: str) -> None:
    """Raise before any socket open if platform mode forbids the host."""
    if not platform_mode_enabled():
        return
    parsed = urlparse(url)
    if is_comfy_org_host(parsed.hostname):
        raise RuntimeError(
            f"Blocked request to {parsed.hostname}: Comfy.org is unavailable in iCerberus platform mode. "
            "Use LLM Gateway aliases (default, embedding) or the mounted S3 workspace."
        )


def platform_auth_header() -> dict[str, str]:
    token = llm_gateway_token()
    if not token:
        return {}
    return {"Authorization": f"Bearer {token}"}


def map_relative_path_for_gateway(path: str) -> str | None:
    """Map a Comfy API relative path to an LLM Gateway path, or None if unsupported."""
    p = path.split("?", 1)[0]
    if p in ("/v1/chat/completions", "/v1/embeddings"):
        return p
    if p.endswith("/v1/chat/completions") or p == "/proxy/openai/v1/chat/completions":
        return "/v1/chat/completions"
    if p.endswith("/v1/embeddings") or p == "/proxy/openai/v1/embeddings":
        return "/v1/embeddings"
    # OpenAI Responses API → chat completions (body adapted by caller).
    if p == "/proxy/openai/v1/responses" or p.startswith("/proxy/openai/v1/responses/"):
        if p.rstrip("/").count("/") > 4 and not p.rstrip("/").endswith("responses"):
            # Poll/get by id is not supported on Gateway; treat as unsupported.
            return None
        return "/v1/chat/completions"
    return None


def force_gateway_model(path: str, data: dict | None) -> dict | None:
    """Rewrite request body so Gateway receives a manifest alias, not a provider model id."""
    if data is None:
        return None
    out = dict(data)
    if path.endswith("/embeddings") or path == "/v1/embeddings":
        out["model"] = "embedding"
    else:
        out["model"] = "default"
    return out


_response_cache: dict[str, dict] = {}


def cache_adapted_response(response_id: str, body: dict) -> None:
    _response_cache[response_id] = body
    # Bound memory for long-lived agent containers.
    if len(_response_cache) > 64:
        oldest = next(iter(_response_cache))
        _response_cache.pop(oldest, None)


def get_cached_adapted_response(response_id: str) -> dict | None:
    return _response_cache.get(response_id)


def chat_completion_to_responses(payload: dict) -> dict:
    """Wrap an OpenAI chat.completions JSON body as a minimal Responses payload."""
    import time
    import uuid

    choice = {}
    if isinstance(payload.get("choices"), list) and payload["choices"]:
        choice = payload["choices"][0] if isinstance(payload["choices"][0], dict) else {}
    message = choice.get("message") if isinstance(choice.get("message"), dict) else {}
    text = message.get("content") if isinstance(message.get("content"), str) else ""
    response_id = payload.get("id") if isinstance(payload.get("id"), str) else f"chatcmpl-{uuid.uuid4().hex[:12]}"
    body = {
        "id": response_id,
        "object": "response",
        "created_at": float(payload.get("created") or time.time()),
        "status": "completed",
        "output": [
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": text}],
            }
        ],
        "error": None,
        "incomplete_details": None,
        "parallel_tool_calls": True,
        "usage": None,
    }
    cache_adapted_response(response_id, body)
    return body


def responses_poll_path_id(path: str) -> str | None:
    """Return response id for GET /proxy/openai/v1/responses/{id}, else None."""
    prefix = "/proxy/openai/v1/responses/"
    if not path.startswith(prefix):
        return None
    rest = path[len(prefix) :].split("?", 1)[0].strip("/")
    return rest or None


def responses_body_to_chat(data: dict | None) -> dict:
    """Best-effort conversion of OpenAI Responses create body → chat.completions."""
    data = data or {}
    messages: list[dict] = []
    raw_input = data.get("input")
    if isinstance(raw_input, str):
        messages.append({"role": "user", "content": raw_input})
    elif isinstance(raw_input, list):
        for item in raw_input:
            if not isinstance(item, dict):
                continue
            role = item.get("role") or "user"
            content = item.get("content")
            if isinstance(content, str):
                messages.append({"role": role, "content": content})
            elif isinstance(content, list):
                parts: list[dict] = []
                text_bits: list[str] = []
                for part in content:
                    if not isinstance(part, dict):
                        continue
                    ptype = part.get("type")
                    if ptype in ("input_text", "text") and isinstance(part.get("text"), str):
                        text_bits.append(part["text"])
                        parts.append({"type": "text", "text": part["text"]})
                    elif ptype in ("input_image", "image_url"):
                        image_url = part.get("image_url")
                        if isinstance(image_url, dict):
                            url = image_url.get("url")
                        else:
                            url = image_url or part.get("image")
                        if isinstance(url, str):
                            # file:// paths become data for Gateway only if already data URLs;
                            # leave as-is for vision-capable Gateway backends.
                            parts.append({"type": "image_url", "image_url": {"url": url}})
                if parts and any(p.get("type") == "image_url" for p in parts):
                    messages.append({"role": role, "content": parts})
                elif text_bits:
                    messages.append({"role": role, "content": "\n".join(text_bits)})
            elif content is None and isinstance(item.get("text"), str):
                messages.append({"role": role, "content": item["text"]})
    if not messages:
        messages.append({"role": "user", "content": ""})
    return {
        "model": "default",
        "messages": messages,
        "stream": False,
    }
