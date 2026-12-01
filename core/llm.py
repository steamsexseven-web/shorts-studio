"""Подключаемый LLM-клиент: Google Gemini или любой OpenAI-совместимый API.

Ответы кэшируются на диске, поэтому повторный запуск проекта не тратит лимиты.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import requests

from config import Settings
from core.utils import extract_json, load_json, log, save_json, stable_hash


class LLMUnavailable(RuntimeError):
    pass


class LLM:
    def __init__(self, settings: Settings):
        self.s = settings
        self.provider = self._pick_provider()
        self.cache_dir: Path = settings.cache_dir / "llm"

    def _pick_provider(self) -> str:
        p = (self.s.llm_provider or "auto").lower()
        if p == "auto":
            if self.s.gemini_api_key:
                return "gemini"
            if self.s.openai_api_key or "localhost" in self.s.openai_base_url or "127.0.0.1" in self.s.openai_base_url:
                return "openai"
            return "none"
        return p

    @property
    def available(self) -> bool:
        return self.provider in ("gemini", "openai")

    # ------------------------------------------------------------------
    def complete(self, system: str, user: str, temperature: float = 0.8, json_mode: bool = True) -> str:
        if not self.available:
            raise LLMUnavailable("LLM не настроен (см. .env.example)")
        model = self.s.gemini_model if self.provider == "gemini" else self.s.openai_model
        key = stable_hash(self.provider, model, system, user, temperature, json_mode)
        cache_file = self.cache_dir / f"{key}.json"
        cached = load_json(cache_file)
        if cached:
            return cached["text"]
        last_err: Exception | None = None
        for attempt in range(4):
            try:
                text = self._gemini(system, user, temperature, json_mode) if self.provider == "gemini" \
                    else self._openai(system, user, temperature, json_mode)
                save_json(cache_file, {"text": text, "model": model})
                return text
            except requests.HTTPError as e:  # 429 / 5xx — ждём и повторяем
                last_err = e
                code = e.response.status_code if e.response is not None else 0
                if code in (429, 500, 502, 503, 504):
                    wait = 4 * (attempt + 1)
                    log.warning(f"LLM {code}, повтор через {wait} c")
                    time.sleep(wait)
                    continue
                raise
            except requests.RequestException as e:
                last_err = e
                time.sleep(3)
        raise RuntimeError(f"LLM не ответил: {last_err}")

    def complete_json(self, system: str, user: str, temperature: float = 0.8) -> Any:
        text = self.complete(system, user, temperature, json_mode=True)
        try:
            return extract_json(text)
        except ValueError:
            fix = self.complete(
                "Ты исправляешь JSON. Верни только валидный JSON без пояснений.", text, 0.0, json_mode=True
            )
            return extract_json(fix)

    # ------------------------------------------------------------------
    def _gemini(self, system: str, user: str, temperature: float, json_mode: bool) -> str:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.s.gemini_model}:generateContent"
        body: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"temperature": temperature},
        }
        if json_mode:
            body["generationConfig"]["responseMimeType"] = "application/json"
        r = requests.post(url, params={"key": self.s.gemini_api_key}, json=body, timeout=180)
        r.raise_for_status()
        data = r.json()
        parts = data["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts)

    def _openai(self, system: str, user: str, temperature: float, json_mode: bool) -> str:
        url = self.s.openai_base_url.rstrip("/") + "/chat/completions"
        headers = {"Content-Type": "application/json"}
        if self.s.openai_api_key:
            headers["Authorization"] = f"Bearer {self.s.openai_api_key}"
        body: dict[str, Any] = {
            "model": self.s.openai_model,
            "temperature": temperature,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        r = requests.post(url, headers=headers, json=body, timeout=180)
        if r.status_code == 400 and json_mode:  # не все провайдеры поддерживают response_format
            body.pop("response_format", None)
            r = requests.post(url, headers=headers, json=body, timeout=180)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]
