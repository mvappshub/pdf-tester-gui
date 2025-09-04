# src/openrouter_client.py
import os
import time
import httpx
from typing import List, Optional, Dict, Any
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
        start_time = time.time()
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        json_data = {
            "model": model,
            "messages": [
                {"role": "system", "content": "You are a helpful assistant."},
                {"role": "user", "content": prompt}
            ]
        }
        try:
            async with httpx.AsyncClient(timeout=60) as client:
                response = await client.post(f"{self.api_url}/chat/completions", headers=headers, json=json_data)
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
                # Try to parse JSON error response
                try:
                    error_data = e.response.json()
                    if "error" in error_data:
                        error_obj = error_data["error"]
                        if isinstance(error_obj, dict):
                            error_text = error_obj.get("message", str(error_obj))
                        elif isinstance(error_obj, str):
                            error_text = error_obj
                        else:
                            error_text = str(error_obj)
                except:
                    pass  # Keep original text if JSON parsing fails
            except:
                error_text = "Unable to read response"



            return {
                "success": False,
                "error": f"HTTP {e.response.status_code}: {error_text}",
                "response_time": time.time() - start_time,
                "tokens_used": 0
            }
        except httpx.TimeoutException as e:
            return {
                "success": False,
                "error": f"Request timeout: {str(e)}",
                "response_time": time.time() - start_time,
                "tokens_used": 0
            }
        except Exception as e:
            return {
                "success": False,
                "error": f"Unexpected error: {str(e)}",
                "response_time": time.time() - start_time,
                "tokens_used": 0
            }
