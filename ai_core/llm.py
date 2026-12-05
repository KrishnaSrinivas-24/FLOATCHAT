"""One JSON-returning chat call, to Gemini or to a local Ollama model, with timing and token counts.

LLM_PROVIDER=gemini (default) uses google-genai with GOOGLE_API_KEY and LLM_MODEL
(default gemini-3.5-flash-lite). LLM_PROVIDER=ollama uses OLLAMA_URL (default http://localhost:11434)
and LLM_MODEL (for example gemma4:e2b-it-qat). LLM_TIMEOUT_SECONDS bounds each call (default 30).
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional

import requests

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"


@dataclass
class LLMResult:
    data: Dict[str, Any]
    ms: float
    input_tokens: int = 0
    output_tokens: int = 0
    model: str = ""


class LLMError(RuntimeError):
    pass


# Tests and the oracle eval replace this with a function (system, user) -> dict.
OVERRIDE: Optional[Callable[[str, str], Dict[str, Any]]] = None


def provider() -> str:
    return os.getenv("LLM_PROVIDER", "gemini").lower()


def model_name() -> str:
    if provider() == "ollama":
        return os.getenv("LLM_MODEL") or os.getenv("OLLAMA_MODEL", "gemma4:e2b-it-qat")
    return os.getenv("LLM_MODEL", DEFAULT_GEMINI_MODEL)


def _timeout() -> float:
    return float(os.getenv("LLM_TIMEOUT_SECONDS", "30"))


def _parse_json(text: str) -> Dict[str, Any]:
    text = (text or "").strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.S)
        if match:
            return json.loads(match.group(0))
        raise LLMError("model did not return JSON")


def complete_json(system: str, user: str, schema: Dict[str, Any]) -> LLMResult:
    started = time.perf_counter()
    if OVERRIDE is not None:
        data = OVERRIDE(system, user)
        return LLMResult(data=data, ms=(time.perf_counter() - started) * 1000, model="override")
    if provider() == "ollama":
        return _ollama(system, user, schema, started)
    return _gemini(system, user, schema, started)


_gemini_client = None


def _gemini(system: str, user: str, schema: Dict[str, Any], started: float) -> LLMResult:
    global _gemini_client
    from google import genai
    from google.genai import types

    if _gemini_client is None:
        key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
        if not key:
            raise LLMError("GOOGLE_API_KEY is not set")
        _gemini_client = genai.Client(
            api_key=key, http_options=types.HttpOptions(timeout=int(_timeout() * 1000))
        )
    model = model_name()
    last_error: Optional[Exception] = None
    for attempt in range(2):  # one retry on rate limit or server error
        try:
            response = _gemini_client.models.generate_content(
                model=model,
                contents=user,
                config=types.GenerateContentConfig(
                    system_instruction=system,
                    temperature=0.0,
                    response_mime_type="application/json",
                    response_json_schema=schema,
                ),
            )
            usage = response.usage_metadata
            return LLMResult(
                data=_parse_json(response.text),
                ms=(time.perf_counter() - started) * 1000,
                input_tokens=(usage.prompt_token_count or 0) if usage else 0,
                output_tokens=((usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0)) if usage else 0,
                model=model,
            )
        except Exception as exc:  # google.genai.errors.APIError and transport errors
            last_error = exc
            code = getattr(exc, "code", None)
            if attempt == 0 and code in (429, 500, 502, 503, 504):
                time.sleep(2)
                continue
            break
    raise LLMError(f"gemini call failed: {str(last_error).splitlines()[0][:200]}")


def _ollama(system: str, user: str, schema: Dict[str, Any], started: float) -> LLMResult:
    url = os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/") + "/api/chat"
    model = model_name()
    try:
        response = requests.post(
            url,
            json={
                "model": model,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "format": schema,
                "stream": False,
                "think": False,
                "options": {"temperature": 0, "num_predict": 512},
            },
            timeout=_timeout() * 10,  # local models on small GPUs are slow
        )
    except requests.RequestException as exc:
        raise LLMError(f"ollama unreachable: {exc.__class__.__name__}") from exc
    if response.status_code != 200:
        raise LLMError(f"ollama error http_{response.status_code}")
    body = response.json()
    return LLMResult(
        data=_parse_json(body.get("message", {}).get("content", "")),
        ms=(time.perf_counter() - started) * 1000,
        input_tokens=body.get("prompt_eval_count", 0) or 0,
        output_tokens=body.get("eval_count", 0) or 0,
        model=model,
    )
