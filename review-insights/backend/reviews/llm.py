"""A small client for any OpenAI-compatible chat API.

OpenAI, Gemini, Groq and Anthropic all accept the OpenAI chat-completions format, so one client
covers them; only the base URL, key name and default model differ. The provider is picked from
whichever key is set (or LLM_PROVIDER if you set more than one).
"""
import json
import logging
import os
import re
import time
from dataclasses import dataclass

import requests

log = logging.getLogger(__name__)

PROVIDERS = {
    # name: (key variable, base URL, model variable, default model, reasoning_effort to send)
    "gemini": ("GEMINI_API_KEY", "https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_MODEL",
               "gemini-3.5-flash", "low"),
    "openai": ("OPENAI_API_KEY", "https://api.openai.com/v1", "OPENAI_MODEL", "gpt-4o-mini", None),
    "groq": ("GROQ_API_KEY", "https://api.groq.com/openai/v1", "GROQ_MODEL", "openai/gpt-oss-120b", "low"),
    "anthropic": ("ANTHROPIC_API_KEY", "https://api.anthropic.com/v1", "ANTHROPIC_MODEL", "claude-haiku-4-5", None),
}


class LLMError(Exception):
    """A call failed, but trying again later might work (rate limit, timeout, bad JSON)."""


class LLMConfigError(LLMError):
    """The provider rejected our setup (bad key, unknown model). Retrying won't help."""


@dataclass
class LLMClient:
    provider: str
    model: str
    api_key: str
    base_url: str
    reasoning_effort: str | None = None
    timeout: int = 120
    max_attempts: int = 6

    def complete_json(self, system: str, user: str) -> dict:
        """Send one prompt and return the JSON object the model answers with."""
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_object"},
        }
        if self.reasoning_effort:
            body["reasoning_effort"] = self.reasoning_effort
        if self.provider in ("openai", "anthropic"):
            body["temperature"] = 0
        text = self._post(body)
        return parse_json(text)

    def _post(self, body: dict) -> str:
        url = f"{self.base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        if self.provider == "anthropic":
            headers["x-api-key"] = self.api_key
        delay = 2
        for attempt in range(1, self.max_attempts + 1):
            try:
                resp = requests.post(url, json=body, headers=headers, timeout=self.timeout)
            except requests.RequestException as exc:
                if attempt == self.max_attempts:
                    raise LLMError(f"Could not reach {self.provider}: {exc}") from exc
                time.sleep(delay)
                delay = min(delay * 2, 30)
                continue

            if resp.status_code == 200:
                try:
                    return resp.json()["choices"][0]["message"]["content"] or ""
                except (ValueError, KeyError, IndexError) as exc:
                    raise LLMError(f"Unexpected response from {self.provider}: {resp.text[:200]}") from exc

            message = resp.text[:300]
            if resp.status_code == 400 and _drop_unsupported_param(body, message):
                continue  # e.g. this model doesn't take reasoning_effort: send again without it
            if resp.status_code in (401, 403, 404):
                raise LLMConfigError(
                    f"{self.provider} rejected the request ({resp.status_code}). Check the API key and the "
                    f"model name '{self.model}'. Provider said: {message}"
                )
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < self.max_attempts:
                wait = _retry_after(resp) or delay
                log.warning("%s returned %s, retrying in %ss", self.provider, resp.status_code, wait)
                time.sleep(wait)
                delay = min(delay * 2, 30)
                continue
            raise LLMError(f"{self.provider} returned {resp.status_code}: {message}")
        raise LLMError(f"{self.provider}: gave up after {self.max_attempts} attempts")


def _drop_unsupported_param(body: dict, error_message: str) -> bool:
    msg = error_message.lower()
    for param in ("reasoning_effort", "temperature", "response_format"):
        if param in body and param.replace("_", "") in msg.replace("_", ""):
            body.pop(param)
            return True
    return False


def _retry_after(resp) -> int | None:
    try:
        return min(int(float(resp.headers.get("retry-after", ""))), 60)
    except ValueError:
        return None


def parse_json(text: str) -> dict:
    """Models sometimes wrap JSON in ```json fences or add a sentence; take the outermost object."""
    text = (text or "").strip()
    try:
        return json.loads(text)
    except ValueError:
        pass
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(0))
        except ValueError:
            pass
    raise LLMError(f"Model did not return valid JSON: {text[:200]}")


def get_client() -> LLMClient | None:
    """The configured client, or None when no key is set (the app still runs, analysis waits)."""
    wanted = os.environ.get("LLM_PROVIDER", "").strip().lower()
    names = [wanted] if wanted in PROVIDERS else list(PROVIDERS)
    for name in names:
        key_var, base_url, model_var, default_model, effort = PROVIDERS[name]
        key = os.environ.get(key_var, "").strip()
        if not key:
            continue
        model = os.environ.get(model_var, "").strip() or os.environ.get("LLM_MODEL", "").strip() or default_model
        return LLMClient(
            provider=name,
            model=model,
            api_key=key,
            base_url=os.environ.get("LLM_BASE_URL", "").strip().rstrip("/") or base_url,
            reasoning_effort=os.environ.get("LLM_REASONING_EFFORT", "").strip() or effort,
        )
    return None


def describe_config() -> dict:
    client = get_client()
    if not client:
        return {"configured": False, "provider": None, "model": None}
    return {"configured": True, "provider": client.provider, "model": client.model}
