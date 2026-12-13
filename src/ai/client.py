"""Talk to the AI service. Standard library only (urllib), so the installer stays small.

OpenAIClient calls the Chat Completions endpoint with a JSON schema for the answer, a timeout
and a few retries. StubClient returns a fixed answer so tests never call (or pay for) the
real service. The model comes from settings (LLM_MODEL), so two models can be compared.
"""
from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

API_URL = "https://api.openai.com/v1/chat/completions"


class AIError(Exception):
    """The AI could not be reached or refused the request. `kind` says why."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind  # 'auth', 'model', 'timeout', 'rate_limit', 'server', 'bad_response', 'no_key'


@dataclass
class Completion:
    text: str
    model: str
    input_tokens: int
    output_tokens: int
    seconds: float


class OpenAIClient:
    def __init__(self, api_key: str, model: str, timeout: float = 45, retries: int = 2,
                 max_output_tokens: int = 12000, reasoning_effort: str | None = "low"):
        if not api_key:
            raise AIError("no_key", "No AI key is set. Add LLM_API_KEY in .env or in Settings.")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.retries = retries
        self.max_output_tokens = max_output_tokens  # includes the model's hidden reasoning tokens
        self.reasoning_effort = reasoning_effort    # 'low' keeps answers fast and cheap

    def complete(self, system: str, user: str, schema: dict | None = None) -> Completion:
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_completion_tokens": self.max_output_tokens,
        }
        if self.reasoning_effort:
            body["reasoning_effort"] = self.reasoning_effort
        if schema:
            body["response_format"] = {"type": "json_schema",
                                       "json_schema": {"name": "answer", "strict": True, "schema": schema}}
        data = json.dumps(body).encode("utf-8")
        last_error: AIError | None = None
        attempt = 0
        while attempt <= self.retries:
            started = time.monotonic()
            req = urllib.request.Request(API_URL, data=data, method="POST", headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            })
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                choice = payload["choices"][0]
                text = choice["message"].get("content") or ""
                usage = payload.get("usage", {})
                if not text.strip():
                    reason = choice.get("finish_reason")
                    raise AIError("bad_response", "The AI returned no answer"
                                  + (" (it ran out of output tokens)" if reason == "length" else f" ({reason})"))
                return Completion(text, payload.get("model", self.model),
                                  int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0)),
                                  round(time.monotonic() - started, 2))
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace")[:500]
                if exc.code in (403, 404) and "model" in detail and ("not_found" in detail or "access" in detail):
                    raise AIError("model", f"Your key works, but it has no access to the model '{self.model}'. "
                                           "Choose another model under Settings, Advanced.")
                if exc.code in (401, 403):
                    raise AIError("auth", "The AI service rejected the key (it may be wrong, revoked or out of credit).")
                if exc.code == 400 and "reasoning_effort" in detail and self.reasoning_effort:
                    self.reasoning_effort = None  # this model has no reasoning setting: ask again without it
                    body.pop("reasoning_effort", None)
                    data = json.dumps(body).encode("utf-8")
                    continue
                if exc.code == 400:
                    raise AIError("bad_request", f"The AI service refused the request: {detail[:300]}")
                last_error = AIError("rate_limit" if exc.code == 429 else "server",
                                     f"The AI service answered with HTTP {exc.code}.")
            except (socket.timeout, TimeoutError):
                last_error = AIError("timeout", f"The AI service did not answer within {self.timeout} seconds.")
            except urllib.error.URLError as exc:
                last_error = AIError("network", f"Could not reach the AI service ({exc.reason}).")
            except (KeyError, IndexError, ValueError):
                last_error = AIError("bad_response", "The AI service sent an answer that could not be read.")
            if attempt < self.retries:
                time.sleep(2 ** attempt)  # 1 s, 2 s
            attempt += 1
        raise last_error or AIError("server", "The AI service failed.")

    def test_key(self) -> None:
        """One tiny request, used by the Test key button."""
        old = self.max_output_tokens, self.retries
        self.max_output_tokens, self.retries = 16, 0
        try:
            self.complete("Reply with OK.", "OK?")
        finally:
            self.max_output_tokens, self.retries = old


class StubClient:
    """Stand-in model for tests: returns whatever answer function it is given."""

    def __init__(self, answer, model: str = "stub"):
        self.answer = answer
        self.model = model

    def complete(self, system: str, user: str, schema: dict | None = None) -> Completion:
        text = self.answer(system, user) if callable(self.answer) else self.answer
        return Completion(text, self.model, len(system + user) // 4, len(text) // 4, 0.0)
