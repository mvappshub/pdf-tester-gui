# src/openrouter_client.py
from __future__ import annotations
import os
import time
from typing import List, Optional, Dict, Any

import httpx
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

class OpenRouterClient:
    def __init__(self, api_key: Optional[str] = None) -> None:
        self.api_key = api_key or os.getenv("OPENROUTER_API_KEY")
        self.api_url = "https://openrouter.ai/api/v1"

    async def list_models_async(self) -> List[str]:
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.get(f"{self.api_url}/models", headers=headers)
            r.raise_for_status()
            data = r.json()
        return [m["id"] for m in data.get("data", [])]

    async def get_completion(self, model: str, prompt: str) -> Dict[str, Any]:
        """
        Text-only convenience wrapper (zpětná kompatibilita).
        """
        start_time = time.time()
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        json_data = {
            "model": model,
            "messages": [
                {"role": "system", "content": "You are a helpful assistant."},
                {"role": "user", "content": prompt},
            ],
        }
        try:
            async with httpx.AsyncClient(timeout=60) as client:
                response = await client.post(
                    f"{self.api_url}/chat/completions", headers=headers, json=json_data
                )
                response.raise_for_status()
                data = response.json()

            content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
            tokens_used = data.get("usage", {}).get("total_tokens", 0)

            return {
                "success": True,
                "content": content,
                "tokens_used": tokens_used,
                "response_time": time.time() - start_time,
            }
        except httpx.HTTPStatusError as e:
            error_text = ""
            try:
                error_text = e.response.text
                try:
                    error_data = e.response.json()
                    if "error" in error_data:
                        err = error_data["error"]
                        if isinstance(err, dict):
                            error_text = err.get("message", str(err))
                        elif isinstance(err, str):
                            error_text = err
                        else:
                            error_text = str(err)
                except Exception:
                    pass
            except Exception:
                error_text = "Unable to read response"
            return {
                "success": False,
                "error": f"HTTP {e.response.status_code}: {error_text}",
                "response_time": time.time() - start_time,
                "tokens_used": 0,
            }
        except httpx.TimeoutException as e:
            return {
                "success": False,
                "error": f"Request timeout: {str(e)}",
                "response_time": time.time() - start_time,
                "tokens_used": 0,
            }
        except Exception as e:
            return {
                "success": False,
                "error": f"Unexpected error: {str(e)}",
                "response_time": time.time() - start_time,
                "tokens_used": 0,
            }

    async def chat_json(self, model: str, system: str, prompt: str) -> Dict[str, Any]:
        """
        JSON-first volání; snaží se donutit model vrátit čistý JSON.
        Při neúspěchu vrátí success=False + raw text (pro repair).
        """
        start_time = time.time()
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            # Pokud model podporuje JSON režim, server to využije/ignoruje benigně
            "response_format": {"type": "json_object"},
            "temperature": 0.1,
        }
        try:
            async with httpx.AsyncClient(timeout=90) as client:
                resp = await client.post(
                    f"{self.api_url}/chat/completions", headers=headers, json=payload
                )
                resp.raise_for_status()
                data = resp.json()

            content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
            tokens_used = data.get("usage", {}).get("total_tokens", 0)

            # pokus o parse JSON
            import json as _json
            try:
                parsed = _json.loads(content)
                return {
                    "success": True,
                    "json": parsed,
                    "raw": content,
                    "tokens_used": tokens_used,
                    "response_time": time.time() - start_time,
                }
            except Exception:
                return {
                    "success": False,
                    "error": "Model did not return valid JSON.",
                    "raw": content,
                    "tokens_used": tokens_used,
                    "response_time": time.time() - start_time,
                }
        except httpx.HTTPStatusError as e:
            return {
                "success": False,
                "error": f"HTTP {e.response.status_code}: {e.response.text}",
                "raw": None,
                "tokens_used": 0,
                "response_time": time.time() - start_time,
            }
        except httpx.TimeoutException as e:
            return {
                "success": False,
                "error": f"Request timeout: {str(e)}",
                "raw": None,
                "tokens_used": 0,
                "response_time": time.time() - start_time,
            }
        except Exception as e:
            return {
                "success": False,
                "error": f"Unexpected error: {str(e)}",
                "raw": None,
                "tokens_used": 0,
                "response_time": time.time() - start_time,
            }
