import pytest
import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch
import json

from src.test_runner import TestRunner, TestResult
from src.openrouter_client import OpenRouterClient
from src.pdf_processor import PDFProcessor
from src.constants import DEFAULT_PROMPT_TEMPLATE


class TestTestRunner:
    def setup_method(self):
        """Setup test fixtures"""
        self.mock_client = Mock(spec=OpenRouterClient)
        self.mock_pdf_processor = Mock(spec=PDFProcessor)
        self.test_runner = TestRunner(self.mock_client, self.mock_pdf_processor)

    def test_init(self):
        """Test TestRunner initialization"""
        assert self.test_runner.client == self.mock_client
        assert self.test_runner.pdf_processor == self.mock_pdf_processor
        assert self.test_runner.prompt_template == DEFAULT_PROMPT_TEMPLATE
        assert self.test_runner._cancel is False
        assert self.test_runner._tasks == []

    def test_request_cancel(self):
        """Test request_cancel sets cancel flag and cancels tasks"""
        # Create mock tasks
        mock_task1 = Mock()
        mock_task1.done.return_value = False
        mock_task1.cancelled.return_value = False

        mock_task2 = Mock()
        mock_task2.done.return_value = True  # Already done

        self.test_runner._tasks = [mock_task1, mock_task2]

        # Call request_cancel
        self.test_runner.request_cancel()

        # Verify cancel flag is set
        assert self.test_runner._cancel is True

        # Verify only non-done task was cancelled
        mock_task1.cancel.assert_called_once()
        assert not hasattr(mock_task2, 'cancel') or not mock_task2.cancel.called

    @pytest.mark.asyncio
    async def test_run_tests_on_files_empty_lists(self):
        """Test run_tests_on_files with empty file/model lists"""
        callback = AsyncMock()

        await self.test_runner.run_tests_on_files([], [], callback)

        # Should not call callback for empty lists
        callback.assert_not_called()
        assert self.test_runner._cancel is False
        assert self.test_runner._tasks == []

    @pytest.mark.asyncio
    async def test_cancel_functionality(self):
        """Test that request_cancel properly cancels running tasks"""
        callback = AsyncMock()

        # Create a task that we can cancel
        async def long_running_task():
            await asyncio.sleep(1)  # Long enough to be cancelled

        task = asyncio.create_task(long_running_task())
        self.test_runner._tasks = [task]

        # Cancel the task
        self.test_runner.request_cancel()

        # Wait a bit for cancellation to take effect
        await asyncio.sleep(0.1)

        # Verify task was cancelled
        assert task.cancelled()
        assert self.test_runner._cancel is True

    @pytest.mark.asyncio
    async def test_try_repair_json_valid(self):
        """Test _try_repair_json with valid JSON that meets schema requirements"""
        raw_text = 'Some text before {"source_type": "pdf", "source_path": "/test.pdf", "tracks": []} some text after'

        result = await self.test_runner._try_repair_json(raw_text)

        assert result == {"source_type": "pdf", "source_path": "/test.pdf", "tracks": []}

    @pytest.mark.asyncio
    async def test_try_repair_json_invalid(self):
        """Test _try_repair_json with invalid JSON"""
        raw_text = 'Some text with no valid JSON'

        result = await self.test_runner._try_repair_json(raw_text)

        assert result is None

    @pytest.mark.asyncio
    async def test_try_repair_json_empty(self):
        """Test _try_repair_json with empty input"""
        result = await self.test_runner._try_repair_json("")
        assert result is None

        result = await self.test_runner._try_repair_json(None)
        assert result is None

    @pytest.mark.asyncio
    async def test_run_single_test_cancelled_early(self):
        """Test _run_single_test raises CancelledError when cancelled"""
        self.test_runner._cancel = True
        callback = AsyncMock()

        with pytest.raises(asyncio.CancelledError):
            await self.test_runner._run_single_test(
                Path("test.pdf"), "model1", callback
            )

    @pytest.mark.asyncio
    async def test_run_single_test_pdf_extraction_error(self):
        """Test _run_single_test handles PDF extraction errors"""
        callback = AsyncMock()

        # Mock PDF processor to raise error
        self.mock_pdf_processor.extract_text.side_effect = ValueError("PDF extraction failed")

        # Should complete with error
        await self.test_runner._run_single_test(
            Path("test.pdf"), "model1", callback
        )

        # Verify callback was called with error result
        callback.assert_called_once()
        result = callback.call_args[0][0]
        assert result.success is False
        assert "PDF extraction failed" in result.error

    @pytest.mark.asyncio
    async def test_metrics_tracking(self):
        """Test that metrics are properly tracked"""
        # Reset metrics
        self.test_runner.metrics = {
            "json_mode_success": 0,
            "json_mode_repair": 0,
            "text_mode_repair": 0,
            "total_autofix": 0,
            "total_tests": 0,
            "cancelled_tests": 0
        }

        callback = AsyncMock()

        # Test cancelled test
        self.test_runner._cancel = True
        with pytest.raises(asyncio.CancelledError):
            await self.test_runner._run_single_test(
                Path("test.pdf"), "model1", callback
            )

        metrics = self.test_runner.get_metrics()
        assert metrics["total_tests"] == 1
        assert metrics["cancelled_tests"] == 1

    @pytest.mark.asyncio
    async def test_json_repair_schema_validation(self):
        """Test that JSON repair validates basic schema"""
        # Test valid JSON with required fields
        valid_json = '{"source_type": "pdf", "source_path": "/test.pdf", "tracks": []}'
        result = await self.test_runner._try_repair_json(valid_json, "test")
        assert result is not None
        assert result["source_type"] == "pdf"

        # Test invalid JSON missing required fields
        invalid_json = '{"some_field": "value"}'
        result = await self.test_runner._try_repair_json(invalid_json, "test")
        assert result is None

        # Test JSON with tracks not being a list
        invalid_tracks = '{"source_type": "pdf", "source_path": "/test.pdf", "tracks": "not a list"}'
        result = await self.test_runner._try_repair_json(invalid_tracks, "test")
        assert result is None

    @pytest.mark.asyncio
    async def test_field_normalization(self):
        """Test that field normalization works correctly"""
        # Test vinylCuttingSheets -> tracks normalization
        vinyl_json = '{"source_type": "pdf", "source_path": "/test.pdf", "vinylCuttingSheets": [{"title": "Test", "side": "A", "position": 1, "length_seconds": 180}]}'
        result = await self.test_runner._try_repair_json(vinyl_json, "test")
        assert result is not None
        assert "tracks" in result
        assert "vinylCuttingSheets" not in result
        assert len(result["tracks"]) == 1
        assert result["tracks"][0]["title"] == "Test"

        # Test songs -> tracks normalization
        songs_json = '{"source_type": "pdf", "source_path": "/test.pdf", "songs": [{"title": "Song", "side": "B", "position": 1, "length_seconds": 200}]}'
        result = await self.test_runner._try_repair_json(songs_json, "test")
        assert result is not None
        assert "tracks" in result
        assert "songs" not in result
        assert len(result["tracks"]) == 1
        assert result["tracks"][0]["title"] == "Song"

        # Test that normal tracks field is preserved
        tracks_json = '{"source_type": "pdf", "source_path": "/test.pdf", "tracks": [{"title": "Track", "side": "A", "position": 1, "length_seconds": 150}]}'
        result = await self.test_runner._try_repair_json(tracks_json, "test")
        assert result is not None
        assert "tracks" in result
        assert len(result["tracks"]) == 1
        assert result["tracks"][0]["title"] == "Track"
