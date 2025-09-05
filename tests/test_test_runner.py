from __future__ import annotations
import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import List, Callable, Awaitable, Any, Dict, Optional
import json

from src.openrouter_client import OpenRouterClient
from src.pdf_processor import PDFProcessor
from src.parsers import parse_duration_to_seconds, normalize_side
from src.models.vinyl_cutting_sheet_model import AlbumData

# Konfigurace
MAX_PROMPT_LENGTH = 4000  # znaky

DEFAULT_PROMPT_TEMPLATE = """Extrahuj z následujícího textu obsah vinyl cutting sheetu a vrať POUZE validní JSON podle tohoto schématu:
{
  "source_type": "pdf",
  "source_path": "<plná cesta k PDF>",
  "album_title": "string or null",
  "tracks": [
    {"title":"string","side":"A|B|C|D|E|F|G|H","position":1,"length_seconds":180}
  ],
  "side_lengths": {"A": "mm:SS", "B": "mm:SS"}
}
POKYNY:
- Vracej JEN JSON (bez vysvětlení, bez komentářů).
- Side normalizuj (např. "I/II"→"A/B", "1/2"→"A/B").
- Pozice musí být 1..n bez duplicit pro každou stranu.
- Pokud chybí délka, dej 0 do "length_seconds". NIKDY nevracej pole "length".
- "source_path" nastav přesně na: {source_path}
- Pokud v textu nic nenajdeš, vrať prázdné "tracks": []

PDF TEXT:
---
{pdf_text}
---
"""

@dataclass
class TestResult:
    file_path: Path
    model: str
    success: bool
    response: str | None = None
    tokens_used: int = 0
    response_time: float = 0.0
    error: str | None = None
    json_result: dict | None = None
    raw: str | None = None


class TestRunner:
    def __init__(self, client: OpenRouterClient, pdf_processor: PDFProcessor, prompt_template: str | None = None):
        self.client = client
        self.pdf_processor = pdf_processor
        self.prompt_template = prompt_template or DEFAULT_PROMPT_TEMPLATE
        self._cancel: bool = False
        self._tasks: list[asyncio.Task[Any]] = []

    def request_cancel(self) -> None:
        """Požadavek na zrušení dalších úloh + zrušení rozběhnutých coroutine."""
        self._cancel = True
        for t in list(self._tasks):
            if not t.done() and not t.cancelled():
                t.cancel()

    async def run_tests_on_files(
        self,
        file_paths: List[Path],
        models: List[str],
        on_result_callback: Callable[[TestResult], Awaitable[None]],
        concurrency: int = 3,
    ):
        """
        Spustí testy s omezením souběhu. Respektuje cancel.
        """
        self._cancel = False
        self._tasks.clear()
        sem = asyncio.Semaphore(concurrency)

        async def bounded(task_coro):
            async with sem:
                return await task_coro

        async def schedule_one(fp: Path, model: str):
            if self._cancel:
                return
            try:
                await bounded(self._run_single_test(fp, model, on_result_callback))
            except asyncio.CancelledError:
                # potichu ignorujeme – uživatel zrušil
                return

        # plánuj postupně; při cancelu přestaneš přidávat nové
        for file_path in file_paths:
            for model in models:
                if self._cancel:
                    break
                t = asyncio.create_task(schedule_one(file_path, model))
                self._tasks.append(t)
            if self._cancel:
                break

        if not self._tasks:
            return

        # počkej na doběhnutí rozplánovaných (zrušené ignoruj)
        results = await asyncio.gather(*self._tasks, return_exceptions=True)
        # uklid
        self._tasks.clear()
        # vyhoď nečekané chyby (ne CancelledError)
        for r in results:
            if isinstance(r, Exception) and not isinstance(r, asyncio.CancelledError):
                # nepropagujeme – GUI stejně zobrazuje chyby per-úlohu
                pass

    async def _try_repair_json(self, raw_text: Optional[str]) -> Optional[dict]:
        """Naivní oprava: vezme první {...} blok a zkusí ho parse."""
        if not raw_text:
            return None
        try:
            start = raw_text.find("{")
            end = raw_text.rfind("}")
            if start != -1 and end != -1 and end > start:
                return json.loads(raw_text[start : end + 1])
        except Exception:
            return None
        return None

    async def _run_single_test(
        self,
        file_path: Path,
        model: str,
        on_result_callback: Callable[[TestResult], Awaitable[None]],
    ):
        # Uživatel zrušil? skonči hned
        if self._cancel:
            raise asyncio.CancelledError()

        try:
            # 1) PDF → text
            pdf_text = self.pdf_processor.extract_text(file_path)
            if not pdf_text.strip():
                raise ValueError(f"No text content extracted from {file_path.name}")

            truncated_text = pdf_text[:MAX_PROMPT_LENGTH]
            prompt = (self.prompt_template or DEFAULT_PROMPT_TEMPLATE).format(
                pdf_text=truncated_text, source_path=str(file_path)
            )

            system = "You strictly output JSON only. No explanations. Domain: vinyl cutting sheets."

            # 2) JSON-first volání
            r_json: Optional[Dict[str, Any]] = None
            if hasattr(self.client, "chat_json"):
                r_json = await self.client.chat_json(model, system, prompt)

            parsed: Optional[Dict[str, Any]] = None
            raw: Optional[str] = None
            tokens_used = 0
            rt = 0.0

            if r_json is not None:
                raw = r_json.get("raw")
                tokens_used = int(r_json.get("tokens_used", 0) or 0)
                rt = float(r_json.get("response_time", 0.0) or 0.0)

                if r_json.get("success"):
                    parsed = r_json.get("json")  # type: ignore[assignment]
                else:
                    parsed = await self._try_repair_json(raw)
                    if not parsed and hasattr(self.client, "get_completion"):
                        r_text = await self.client.get_completion(model, prompt)
                        if r_text.get("success"):
                            raw2 = r_text.get("content") or ""
                            repaired = await self._try_repair_json(raw2)
                            if repaired:
                                parsed = repaired
                                raw = raw2
                                tokens_used = int(r_text.get("tokens_used", 0) or 0)
                                rt = float(r_text.get("response_time", 0.0) or 0.0)
                    if not parsed:
                        err_msg = r_json.get("error") or "Model did not return JSON"
                        raise RuntimeError(err_msg)
            else:
                # čistě textová větev
                r_text = await self.client.get_completion(model, prompt)
                if not r_text.get("success"):
                    raise RuntimeError(r_text.get("error") or "Unknown API error")
                raw = r_text.get("content") or ""
                tokens_used = int(r_text.get("tokens_used", 0) or 0)
                rt = float(r_text.get("response_time", 0.0) or 0.0)
                parsed = await self._try_repair_json(raw)
                if not parsed:
                    raise RuntimeError("Model did not return JSON")

            if parsed is None:
                raise RuntimeError("Parsed JSON is None after repair.")

            # 3) Normalizace + validace
            parsed["source_type"] = "pdf"
            parsed["source_path"] = str(file_path)
            for t in parsed.get("tracks", []):
                t["side"] = normalize_side(t.get("side", "A"))
                if "length_seconds" not in t or not isinstance(t["length_seconds"], int):
                    raw_len = t.get("length") or t.get("duration") or ""
                    t["length_seconds"] = parse_duration_to_seconds(str(raw_len))

            album = AlbumData.model_validate(parsed)

            result = TestResult(
                file_path=file_path,
                model=model,
                success=True,
                response=json.dumps(album.model_dump(), ensure_ascii=False, indent=2),
                tokens_used=tokens_used,
                response_time=rt,
                json_result=album.model_dump(),
                raw=raw,
            )
        except asyncio.CancelledError:
            # nevoláme callback; tiché ukončení
            return
        except Exception as e:
            result = TestResult(
                file_path=file_path,
                model=model,
                success=False,
                error=str(e),
            )

        await on_result_callback(result)
