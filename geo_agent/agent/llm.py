"""Model provider (DESIGN.md section 6). Chosen by AGENT_PROVIDER; DeepSeek for now (OpenAI-compatible
chat completions with tool calling). Another provider only needs a class with the same `chat`.
"""

import os
import time

import httpx
from dotenv import load_dotenv
from pydantic import BaseModel

load_dotenv()


class LLMError(RuntimeError):
    pass


class LLMResponse(BaseModel):
    content: str | None
    tool_calls: list[dict]      # OpenAI format: {id, type, function: {name, arguments (JSON string)}}
    usage: dict
    ms: int                     # total, including a retry
    attempts: int = 1


class OpenAICompatibleLLM:
    def __init__(self, base_url: str, api_key: str, model: str, temperature: float = 0.2, timeout: float = 25):
        self.url = f"{base_url.rstrip('/')}/chat/completions"
        self.model = model
        self.temperature = temperature
        self.timeout = timeout
        self.http = httpx.Client(timeout=timeout, headers={"Authorization": f"Bearer {api_key}"})

    def chat(self, messages: list[dict], tools: list[dict], deadline: float | None = None) -> LLMResponse:
        """`deadline` (time.time() value): never wait past it, so one hung call can't eat the turn."""
        body = {"model": self.model, "temperature": self.temperature, "messages": messages}
        if tools:
            body["tools"] = tools
        last, t_start = None, time.time()
        for attempt in (1, 2):  # one retry (DESIGN.md section 3 D)
            timeout = self.timeout if deadline is None else min(self.timeout, deadline - time.time())
            if timeout < 2:
                last = last or "no time left in this turn"
                break
            try:
                r = self.http.post(self.url, json=body, timeout=timeout)
            except httpx.HTTPError as e:
                last = f"{type(e).__name__}"
            else:
                if r.status_code == 200:
                    msg = r.json()["choices"][0]["message"]
                    return LLMResponse(content=msg.get("content"), tool_calls=msg.get("tool_calls") or [],
                                       usage=r.json().get("usage") or {}, ms=round((time.time() - t_start) * 1000),
                                       attempts=attempt)
                last = f"HTTP {r.status_code}: {r.text[:200]}"
                if r.status_code < 500 and r.status_code != 429:
                    break  # a request error won't fix itself
            if attempt == 1:
                time.sleep(1)
        raise LLMError(last or "unknown error")


def make_llm() -> OpenAICompatibleLLM:
    provider = os.environ.get("AGENT_PROVIDER", "deepseek").lower()
    if provider == "deepseek":
        return OpenAICompatibleLLM("https://api.deepseek.com", os.environ["DEEPSEEK_API_KEY"],
                                   os.environ.get("DEEPSEEK_MODEL", "deepseek-chat"))
    raise ValueError(f"AGENT_PROVIDER '{provider}' is not supported yet (supported: deepseek)")
