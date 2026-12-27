"""Configurable LLM and Multimodal AI client with local heuristic fallback."""

from __future__ import annotations

import base64
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from backend.config import settings


def _extract_json_block(text: str) -> Any:
    text = text.strip()
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if m:
        text = m.group(1).strip()
    try:
        return json.loads(text)
    except Exception:
        # Try finding first { or [
        for open_ch, close_ch in [("{", "}"), ("[", "]")]:
            i = text.find(open_ch)
            j = text.rfind(close_ch)
            if i != -1 and j > i:
                try:
                    return json.loads(text[i : j + 1])
                except Exception:
                    pass
    return None


class LLMClient:
    """Unified interface for Ollama (local), OpenAI, Gemini, Anthropic, OpenAI-compatible, or local heuristic fallback."""

    def is_external_configured(self) -> bool:
        p = (settings.llm_provider or "local_heuristic").lower()
        if p == "ollama":
            return True
        if p in ("openai", "openai_compatible") and settings.openai_api_key:
            return True
        if p == "gemini" and settings.gemini_api_key:
            return True
        if p == "anthropic" and settings.anthropic_api_key:
            return True
        return False

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        image_paths: Optional[List[Path]] = None,
        timeout: int = 60,
    ) -> Optional[Any]:
        provider = (settings.llm_provider or "local_heuristic").lower()
        if not self.is_external_configured():
            return None

        try:
            if provider == "ollama":
                return self._call_ollama(system_prompt, user_prompt, image_paths, timeout)
            if provider in ("openai", "openai_compatible"):
                return self._call_openai(system_prompt, user_prompt, image_paths, timeout)
            if provider == "gemini":
                return self._call_gemini(system_prompt, user_prompt, image_paths, timeout)
            if provider == "anthropic":
                return self._call_anthropic(system_prompt, user_prompt, image_paths, timeout)
        except Exception:
            return None
        return None

    def _call_ollama(
        self,
        system_prompt: str,
        user_prompt: str,
        image_paths: Optional[List[Path]],
        timeout: int,
    ) -> Optional[Any]:
        model = settings.llm_model or "llama3.1:8b"
        msg: Dict[str, Any] = {"role": "user", "content": user_prompt}
        imgs = [self._encode_image_b64(img) for img in (image_paths or [])[:3] if img.exists()]
        if imgs:
            msg["images"] = imgs
        url = f"{settings.ollama_base_url.rstrip('/')}/api/chat"
        payload = {
            "model": model,
            "stream": False,
            "format": "json",
            "messages": [{"role": "system", "content": system_prompt}, msg],
        }
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, json=payload)
            resp.raise_for_status()
            text = resp.json().get("message", {}).get("content", "")
            return _extract_json_block(text)

    def _encode_image_b64(self, path: Path) -> str:
        return base64.b64encode(path.read_bytes()).decode("utf-8")

    def _call_openai(
        self,
        system_prompt: str,
        user_prompt: str,
        image_paths: Optional[List[Path]],
        timeout: int,
    ) -> Optional[Any]:
        model = settings.llm_model or "gpt-4o-mini"
        content: List[Dict[str, Any]] = [{"type": "text", "text": user_prompt}]
        for img in (image_paths or [])[:4]:
            if img.exists():
                b64 = self._encode_image_b64(img)
                content.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/jpeg;base64,{b64}"},
                    }
                )
        url = f"{settings.openai_base_url.rstrip('/')}/chat/completions"
        headers = {"Authorization": f"Bearer {settings.openai_api_key}"}
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": content},
            ],
            "temperature": 0.4,
        }
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            text = resp.json()["choices"][0]["message"]["content"]
            return _extract_json_block(text)

    def _call_gemini(
        self,
        system_prompt: str,
        user_prompt: str,
        image_paths: Optional[List[Path]],
        timeout: int,
    ) -> Optional[Any]:
        model = settings.llm_model or "gemini-2.0-flash"
        parts: List[Dict[str, Any]] = [{"text": f"{system_prompt}\n\n{user_prompt}"}]
        for img in (image_paths or [])[:4]:
            if img.exists():
                parts.append(
                    {
                        "inline_data": {
                            "mime_type": "image/jpeg",
                            "data": self._encode_image_b64(img),
                        }
                    }
                )
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent?key={settings.gemini_api_key}"
        )
        payload = {"contents": [{"parts": parts}]}
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            return _extract_json_block(text)

    def _call_anthropic(
        self,
        system_prompt: str,
        user_prompt: str,
        image_paths: Optional[List[Path]],
        timeout: int,
    ) -> Optional[Any]:
        model = settings.llm_model or "claude-3-5-sonnet-latest"
        content: List[Dict[str, Any]] = []
        for img in (image_paths or [])[:4]:
            if img.exists():
                content.append(
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": "image/jpeg",
                            "data": self._encode_image_b64(img),
                        },
                    }
                )
        content.append({"type": "text", "text": user_prompt})
        headers = {
            "x-api-key": settings.anthropic_api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        payload = {
            "model": model,
            "max_tokens": 2048,
            "system": system_prompt,
            "messages": [{"role": "user", "content": content}],
        }
        with httpx.Client(timeout=timeout) as client:
            resp = client.post("https://api.anthropic.com/v1/messages", headers=headers, json=payload)
            resp.raise_for_status()
            text = resp.json()["content"][0]["text"]
            return _extract_json_block(text)


llm_client = LLMClient()
