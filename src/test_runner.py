# src/test_runner.py
from __future__ import annotations
import asyncio
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Callable, Awaitable

from src.openrouter_client import OpenRouterClient
from src.pdf_processor import PDFProcessor

# Configuration constants
MAX_PROMPT_LENGTH = 4000  # Maximum characters to include in prompt
DEFAULT_PROMPT_TEMPLATE = "Summarize the following text extracted from a PDF document in 3-5 bullet points:\n\n---\n{pdf_text}\n---"

@dataclass
class TestResult:
    file_path: Path
    model: str
    success: bool
    response: str | None = None
    tokens_used: int = 0
    response_time: float = 0.0
    error: str | None = None

class TestRunner:
    def __init__(self, client: OpenRouterClient, pdf_processor: PDFProcessor, prompt_template: str | None = None):
        self.client = client
        self.pdf_processor = pdf_processor
        self.prompt_template = prompt_template or DEFAULT_PROMPT_TEMPLATE

    async def run_tests_on_files(
        self,
        file_paths: List[Path],
        models: List[str],
        on_result_callback: Callable[[TestResult], Awaitable[None]],
    ):
        """Runs tests concurrently for all file/model combinations."""
        tasks = []
        for file_path in file_paths:
            for model in models:
                task = self._run_single_test(file_path, model, on_result_callback)
                tasks.append(task)
        await asyncio.gather(*tasks)

    async def _run_single_test(
        self,
        file_path: Path,
        model: str,
        on_result_callback: Callable[[TestResult], Awaitable[None]],
    ):
        """Performs a single test and invokes the callback with the result."""
        try:
            # 1. Extract text from PDF
            pdf_text = self.pdf_processor.extract_text(file_path)
            if not pdf_text.strip():
                raise ValueError(f"No text content extracted from {file_path.name}")

            # 2. Create a prompt using template
            truncated_text = pdf_text[:MAX_PROMPT_LENGTH]
            prompt = self.prompt_template.format(pdf_text=truncated_text)
            # 3. Call the model
            result_dict = await self.client.get_completion(model, prompt)

            # 4. Create and send result
            if result_dict.get("success"):
                result = TestResult(
                    file_path=file_path,
                    model=model,
                    success=True,
                    response=result_dict.get("content"),
                    tokens_used=result_dict.get("tokens_used", 0),
                    response_time=result_dict.get("response_time", 0.0),
                )
            else:
                raise RuntimeError(result_dict.get("error", "Unknown API error"))

        except Exception as e:
            result = TestResult(
                file_path=file_path,
                model=model,
                success=False,
                error=str(e),
            )
        
        await on_result_callback(result)