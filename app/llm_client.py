from __future__ import annotations

import json
import os
import urllib.request
from typing import Any, Dict, List


class OpenAICompatClient:
    def __init__(self) -> None:
        self.base_url = os.getenv("QWEN_API_BASE", "http://10.200.30.101:60080/v1").rstrip("/")
        self.api_key = os.getenv("QWEN_API_KEY", "gpustack_1ef7db4d8df8d48a_f56f3dc0aabd39aa0b00f79a6d531dbd")
        self.model = os.getenv("QWEN_MODEL", "qwen3-235b-instruct")

    def chat(self, messages: List[Dict[str, str]], temperature: float = 0.2, max_tokens: int = 800) -> str:
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url=f"{self.base_url}/chat/completions",
            data=data,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = resp.read().decode("utf-8")
            obj = json.loads(body)
            return obj["choices"][0]["message"]["content"]


def extract_json_block(text: str) -> Dict[str, Any]:
    raw = text.strip()
    if raw.startswith("```"):
        parts = raw.split("```")
        for p in parts:
            p = p.strip()
            if p.startswith("json"):
                p = p[4:].strip()
            if p.startswith("{") and p.endswith("}"):
                return json.loads(p)
    start = raw.find("{")
    end = raw.rfind("}")
    if start >= 0 and end > start:
        return json.loads(raw[start : end + 1])
    raise ValueError("No JSON object found in model output")
