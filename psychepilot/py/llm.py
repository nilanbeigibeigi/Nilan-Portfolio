"""Provider-agnostic LLM client. Plain HTTP (httpx), no vendor SDK lock-in.

LLM_PROVIDER = anthropic | openai | ollama | mock
'mock' needs no key: the agent falls back to its rule-based engine,
so the project always runs (demos, tests, CI).
"""
import json
import os
import re

TIMEOUT = float(os.getenv("LLM_TIMEOUT", "60"))


class LLMError(Exception):
    pass


def _extract_json(text):
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise LLMError("No JSON object in model output")
    return json.loads(text[start : end + 1])


class LLM:
    def __init__(self, provider=None):
        self.provider = (provider or os.getenv("LLM_PROVIDER", "mock")).lower()

    @property
    def enabled(self):
        return self.provider != "mock"

    def complete(self, system, user, max_tokens=2000):
        global httpx
        import httpx  # lazy: not needed in mock mode / browser
        if self.provider == "anthropic":
            return self._anthropic(system, user, max_tokens)
        if self.provider == "openai":
            return self._openai(system, user, max_tokens)
        if self.provider == "ollama":
            return self._ollama(system, user)
        raise LLMError("Mock provider has no model; use rule-based fallback")

    def complete_json(self, system, user, max_tokens=2000):
        return _extract_json(self.complete(system + "\nReturn ONLY valid JSON.", user, max_tokens))

    def _anthropic(self, system, user, max_tokens):
        key = os.getenv("ANTHROPIC_API_KEY")
        if not key:
            raise LLMError("ANTHROPIC_API_KEY not set")
        r = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={
                "model": os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5"),
                "max_tokens": max_tokens,
                "system": system,
                "messages": [{"role": "user", "content": user}],
            },
            timeout=TIMEOUT,
        )
        if r.status_code != 200:
            raise LLMError(f"Anthropic {r.status_code}: {r.text[:200]}")
        return "".join(b.get("text", "") for b in r.json()["content"])

    def _openai(self, system, user, max_tokens):
        key = os.getenv("OPENAI_API_KEY")
        if not key:
            raise LLMError("OPENAI_API_KEY not set")
        r = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                "max_tokens": max_tokens,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            },
            timeout=TIMEOUT,
        )
        if r.status_code != 200:
            raise LLMError(f"OpenAI {r.status_code}: {r.text[:200]}")
        return r.json()["choices"][0]["message"]["content"]

    def _ollama(self, system, user):
        base = os.getenv("OLLAMA_URL", "http://localhost:11434")
        r = httpx.post(
            f"{base}/api/chat",
            json={
                "model": os.getenv("OLLAMA_MODEL", "llama3.1"),
                "stream": False,
                "format": "json",
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            },
            timeout=TIMEOUT,
        )
        if r.status_code != 200:
            raise LLMError(f"Ollama {r.status_code}: {r.text[:200]}")
        return r.json()["message"]["content"]
