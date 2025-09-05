# src/test_runner.py
from __future__ import annotations
import asyncio
import logging
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import List, Callable, Awaitable, Any, Dict, Optional
import json

from src.openrouter_client import OpenRouterClient
from src.pdf_processor import PDFProcessor
from src.parsers import parse_duration_to_seconds, normalize_side
from src.models.vinyl_cutting_sheet_model import AlbumData
from src.constants import DEFAULT_PROMPT_TEMPLATE, MAX_PROMPT_LENGTH

# Setup logger
logger = logging.getLogger(__name__)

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

        # Metriky pro sledování úspěšnosti
        self.metrics = {
            "json_mode_success": 0,
            "json_mode_repair": 0,
            "text_mode_repair": 0,
            "total_autofix": 0,
            "total_tests": 0,
            "cancelled_tests": 0
        }

    def request_cancel(self) -> None:
        """Požadavek na zrušení dalších úloh + zrušení rozběhnutých coroutine."""
        self._cancel = True
        for t in list(self._tasks):
            if not t.done() and not t.cancelled():
                t.cancel()

    def get_metrics(self) -> dict:
        """Vrátí aktuální metriky úspěšnosti."""
        return self.metrics.copy()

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

    async def _try_repair_json(self, raw_text: Optional[str], correlation_id: str = "unknown") -> Optional[dict]:
        """
        Pokusí se opravit JSON s omezenou tolerancí.
        Vyžaduje základní schema shodu pro úspěch.
        """
        if not raw_text:
            logger.warning(f"[{correlation_id}] JSON repair attempted on empty text")
            return None

        # Pokus o extrakci JSON bloku
        try:
            start = raw_text.find("{")
            end = raw_text.rfind("}")
            if start == -1 or end == -1 or end <= start:
                logger.warning(f"[{correlation_id}] JSON repair failed - no valid JSON structure found")
                return None

            extracted = raw_text[start : end + 1]
            result = json.loads(extracted)

            # Normalizace názvů polí - některé modely používají jiné názvy
            field_mappings = {
                "vinylCuttingSheets": "tracks",
                "vinyl_cutting_sheets": "tracks",
                "songs": "tracks",
                "tracklist": "tracks",
                "track_list": "tracks"
            }

            for old_field, new_field in field_mappings.items():
                if old_field in result and new_field not in result:
                    result[new_field] = result.pop(old_field)
                    logger.info(f"[{correlation_id}] Normalized field name: {old_field} -> {new_field}")

            # Základní schema validace - vyžadujeme klíčové pole
            required_fields = ["source_type", "source_path", "tracks"]
            missing_fields = [field for field in required_fields if field not in result]

            if missing_fields:
                logger.warning(f"[{correlation_id}] JSON repair failed - missing required fields: {missing_fields}")
                return None

            # Ověř že tracks je list
            if not isinstance(result.get("tracks"), list):
                logger.warning(f"[{correlation_id}] JSON repair failed - tracks is not a list")
                return None

            repair_ratio = len(extracted) / len(raw_text)
            logger.warning(f"[{correlation_id}] JSON repair successful - extracted {len(extracted)} chars from {len(raw_text)} chars (ratio: {repair_ratio:.2f})")

            # Pokud je repair ratio příliš malý, může jít o náhodný JSON fragment
            if repair_ratio < 0.1:
                logger.warning(f"[{correlation_id}] JSON repair suspicious - very low extraction ratio {repair_ratio:.2f}")

            return result

        except Exception as e:
            logger.warning(f"[{correlation_id}] JSON repair failed: {e}")
            return None

    async def _run_single_test(
        self,
        file_path: Path,
        model: str,
        on_result_callback: Callable[[TestResult], Awaitable[None]],
    ):
        # Generate correlation ID for this test run
        correlation_id = str(uuid.uuid4())[:8]

        logger.info(f"[{correlation_id}] Starting test: {file_path.name} with {model}")
        self.metrics["total_tests"] += 1

        # Uživatel zrušil? skonči hned
        if self._cancel:
            logger.info(f"[{correlation_id}] Test cancelled before start")
            self.metrics["cancelled_tests"] += 1
            raise asyncio.CancelledError()

        try:
            # 1) PDF → text
            pdf_text = self.pdf_processor.extract_text(file_path)  # zachováno z tvé verze
            if not pdf_text.strip():
                raise ValueError(f"No text content extracted from {file_path.name}")

            truncated_text = pdf_text[:MAX_PROMPT_LENGTH]
            prompt = (self.prompt_template or DEFAULT_PROMPT_TEMPLATE).format(
                pdf_text=truncated_text, source_path=str(file_path)
            )

            system = "You strictly output JSON only. No explanations. Domain: vinyl cutting sheets."

            # 2) Primárně JSON režim; pokud klient nemá chat_json, padneme zpět na text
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
                    logger.info(f"[{correlation_id}] JSON mode successful")
                    self.metrics["json_mode_success"] += 1
                else:
                    logger.warning(f"[{correlation_id}] JSON mode failed, attempting repair")
                    # zkus repair z raw
                    parsed = await self._try_repair_json(raw, correlation_id)
                    if parsed:
                        self.metrics["json_mode_repair"] += 1
                    if not parsed:
                        logger.warning(f"[{correlation_id}] JSON repair failed, falling back to text mode")
                        # fallback: stará metoda get_completion
                        if hasattr(self.client, "get_completion"):
                            r_text = await self.client.get_completion(model, prompt)
                            if r_text.get("success"):
                                raw2 = r_text.get("content") or ""
                                repaired = await self._try_repair_json(raw2, correlation_id)
                                if repaired:
                                    parsed = repaired
                                    raw = raw2
                                    tokens_used = int(r_text.get("tokens_used", 0) or 0)
                                    rt = float(r_text.get("response_time", 0.0) or 0.0)
                                    logger.info(f"[{correlation_id}] Text mode + repair successful")
                                    self.metrics["text_mode_repair"] += 1
                    if not parsed:
                        err_msg = r_json.get("error") or "Model did not return JSON"
                        logger.error(f"[{correlation_id}] All JSON attempts failed: {err_msg}")
                        raise RuntimeError(err_msg)
            else:
                # čistě textová větev (zpětná kompatibilita)
                logger.info(f"[{correlation_id}] Using text mode (no chat_json support)")
                r_text = await self.client.get_completion(model, prompt)
                if not r_text.get("success"):
                    raise RuntimeError(r_text.get("error") or "Unknown API error")
                raw = r_text.get("content") or ""
                tokens_used = int(r_text.get("tokens_used", 0) or 0)
                rt = float(r_text.get("response_time", 0.0) or 0.0)
                parsed = await self._try_repair_json(raw, correlation_id)
                if not parsed:
                    logger.error(f"[{correlation_id}] Text mode repair failed")
                    raise RuntimeError("Model did not return JSON")

            # 3) Last-mile normalizace + Pydantic validace
            # (Pylance: parsed je nyní prokazatelně dict)
            if parsed is None:
                raise RuntimeError("Parsed JSON is None after repair.")

            # Normalizace názvů polí - některé modely používají jiné názvy
            field_mappings = {
                "vinylCuttingSheets": "tracks",
                "vinyl_cutting_sheets": "tracks",
                "songs": "tracks",
                "tracklist": "tracks",
                "track_list": "tracks"
            }

            for old_field, new_field in field_mappings.items():
                if old_field in parsed and new_field not in parsed:
                    parsed[new_field] = parsed.pop(old_field)
                    logger.info(f"[{correlation_id}] Normalized field name: {old_field} -> {new_field}")

            # Log autofixy as warnings
            autofix_fields = []
            if "source_type" not in parsed or parsed["source_type"] != "pdf":
                autofix_fields.append("source_type")
            if "source_path" not in parsed or parsed["source_path"] != str(file_path):
                autofix_fields.append("source_path")

            parsed["source_type"] = "pdf"
            parsed["source_path"] = str(file_path)

            track_fixes = 0
            for t in parsed.get("tracks", []):
                original_side = t.get("side", "A")
                normalized_side = normalize_side(original_side)
                if original_side != normalized_side:
                    track_fixes += 1
                t["side"] = normalized_side
                if "length_seconds" not in t or not isinstance(t["length_seconds"], int):
                    raw_len = t.get("length") or t.get("duration") or ""
                    t["length_seconds"] = parse_duration_to_seconds(str(raw_len))
                    track_fixes += 1

            if autofix_fields or track_fixes > 0:
                self.metrics["total_autofix"] += 1
                logger.warning(f"[{correlation_id}] Applied autofix - fields: {autofix_fields}, track_fixes: {track_fixes}")

            album = AlbumData.model_validate(parsed)
            track_count = len(album.tracks)
            logger.info(f"[{correlation_id}] Validation successful - {track_count} tracks extracted")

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
            logger.info(f"[{correlation_id}] Test completed successfully - {tokens_used} tokens, {rt:.2f}s")
        except asyncio.CancelledError:
            # Volej callback se stavem cancelled místo tichého ukončení
            logger.info(f"[{correlation_id}] Test cancelled")
            self.metrics["cancelled_tests"] += 1
            result = TestResult(
                file_path=file_path,
                model=model,
                success=False,
                error="cancelled",
            )
            await on_result_callback(result)
            return
        except Exception as e:
            logger.error(f"[{correlation_id}] Test failed: {e}")
            result = TestResult(
                file_path=file_path,
                model=model,
                success=False,
                error=str(e),
            )

        await on_result_callback(result)
