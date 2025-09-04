import pytest
import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch
from dataclasses import dataclass

from src.test_runner import TestRunner, TestResult
from src.openrouter_client import OpenRouterClient
from src.pdf_processor import PDFProcessor


class TestTestRunner:
    def setup_method(self):
        self.mock_client = Mock(spec=OpenRouterClient)
        self.mock_pdf_processor = Mock(spec=PDFProcessor)
        self.test_runner = TestRunner(self.mock_client, self.mock_pdf_processor)

    @pytest.mark.asyncio
    async def test_run_single_test_success(self):
        """Test successful single test execution"""
        # Setup mocks
        test_file = Path("test.pdf")
        test_model = "test-model"
        
        # Mock PDF processor to return valid text
        self.mock_pdf_processor.extract_text.return_value = "Sample PDF text content"
        
        # Mock OpenRouter client to return successful response
        self.mock_client.get_completion = AsyncMock(return_value={
            "success": True,
            "content": "This is a test summary",
            "tokens_used": 150,
            "response_time": 2.5
        })
        
        # Mock callback
        callback_results = []
        async def mock_callback(result: TestResult):
            callback_results.append(result)
        
        # Execute test
        await self.test_runner._run_single_test(test_file, test_model, mock_callback)
        
        # Verify results
        assert len(callback_results) == 1
        result = callback_results[0]
        
        assert result.file_path == test_file
        assert result.model == test_model
        assert result.success is True
        assert result.response == "This is a test summary"
        assert result.tokens_used == 150
        assert result.response_time == 2.5
        assert result.error is None

    @pytest.mark.asyncio
    async def test_run_single_test_pdf_extraction_failure(self):
        """Test handling of PDF text extraction failure"""
        test_file = Path("test.pdf")
        test_model = "test-model"

        # Mock PDF processor to return empty text
        self.mock_pdf_processor.extract_text.return_value = ""

        callback_results = []
        async def mock_callback(result: TestResult):
            callback_results.append(result)

        # Execute test
        await self.test_runner._run_single_test(test_file, test_model, mock_callback)

        # Verify error handling
        assert len(callback_results) == 1
        result = callback_results[0]

        assert result.file_path == test_file
        assert result.model == test_model
        assert result.success is False
        assert result.response is None
        assert result.error is not None
        assert "No text content extracted" in result.error

    @pytest.mark.asyncio
    async def test_run_single_test_pdf_extraction_exception(self):
        """Test handling when PDF extraction raises exception"""
        test_file = Path("test.pdf")
        test_model = "test-model"

        # Mock PDF processor to raise ValueError (new behavior)
        self.mock_pdf_processor.extract_text.side_effect = ValueError("Failed to extract text from PDF: corrupted file")

        callback_results = []
        async def mock_callback(result: TestResult):
            callback_results.append(result)

        # Execute test
        await self.test_runner._run_single_test(test_file, test_model, mock_callback)

        # Verify error handling
        assert len(callback_results) == 1
        result = callback_results[0]

        assert result.success is False
        assert "Failed to extract text from PDF" in result.error

    @pytest.mark.asyncio
    async def test_run_single_test_api_failure(self):
        """Test handling of OpenRouter API failure"""
        test_file = Path("test.pdf")
        test_model = "test-model"
        
        # Mock PDF processor to return valid text
        self.mock_pdf_processor.extract_text.return_value = "Valid PDF content"
        
        # Mock OpenRouter client to return API error
        self.mock_client.get_completion = AsyncMock(return_value={
            "success": False,
            "error": "HTTP error: 401 Unauthorized"
        })
        
        callback_results = []
        async def mock_callback(result: TestResult):
            callback_results.append(result)
        
        # Execute test
        await self.test_runner._run_single_test(test_file, test_model, mock_callback)
        
        # Verify error handling
        assert len(callback_results) == 1
        result = callback_results[0]
        
        assert result.file_path == test_file
        assert result.model == test_model
        assert result.success is False
        assert result.response is None
        assert result.error is not None
        assert "HTTP error: 401 Unauthorized" in result.error

    @pytest.mark.asyncio
    async def test_run_single_test_exception_handling(self):
        """Test handling of unexpected exceptions"""
        test_file = Path("test.pdf")
        test_model = "test-model"
        
        # Mock PDF processor to raise exception
        self.mock_pdf_processor.extract_text.side_effect = Exception("Unexpected error")
        
        callback_results = []
        async def mock_callback(result: TestResult):
            callback_results.append(result)
        
        # Execute test
        await self.test_runner._run_single_test(test_file, test_model, mock_callback)
        
        # Verify error handling
        assert len(callback_results) == 1
        result = callback_results[0]
        
        assert result.success is False
        assert result.error == "Unexpected error"

    @pytest.mark.asyncio
    async def test_run_tests_on_files_multiple_combinations(self):
        """Test running tests on multiple file/model combinations"""
        test_files = [Path("file1.pdf"), Path("file2.pdf")]
        test_models = ["model1", "model2"]
        
        # Mock PDF processor
        self.mock_pdf_processor.extract_text.return_value = "Sample content"
        
        # Mock OpenRouter client
        self.mock_client.get_completion = AsyncMock(return_value={
            "success": True,
            "content": "Summary",
            "tokens_used": 100,
            "response_time": 1.0
        })
        
        callback_results = []
        async def mock_callback(result: TestResult):
            callback_results.append(result)
        
        # Execute tests
        await self.test_runner.run_tests_on_files(test_files, test_models, mock_callback)
        
        # Verify all combinations were tested
        assert len(callback_results) == 4  # 2 files × 2 models
        
        # Check that all file/model combinations are present
        combinations = [(r.file_path, r.model) for r in callback_results]
        expected_combinations = [
            (Path("file1.pdf"), "model1"),
            (Path("file1.pdf"), "model2"),
            (Path("file2.pdf"), "model1"),
            (Path("file2.pdf"), "model2")
        ]
        
        for expected in expected_combinations:
            assert expected in combinations

    @pytest.mark.asyncio
    async def test_prompt_construction_and_truncation(self):
        """Test that prompt is constructed correctly and text is truncated"""
        test_file = Path("test.pdf")
        test_model = "test-model"
        
        # Create long text that should be truncated
        long_text = "A" * 5000  # Longer than 4000 char limit
        self.mock_pdf_processor.extract_text.return_value = long_text
        
        # Capture the prompt sent to API
        captured_prompts = []
        async def capture_completion(model, prompt):
            captured_prompts.append(prompt)
            return {
                "success": True,
                "content": "Summary",
                "tokens_used": 100,
                "response_time": 1.0
            }
        
        self.mock_client.get_completion = capture_completion
        
        callback_results = []
        async def mock_callback(result: TestResult):
            callback_results.append(result)
        
        # Execute test
        await self.test_runner._run_single_test(test_file, test_model, mock_callback)
        
        # Verify prompt construction and truncation
        assert len(captured_prompts) == 1
        prompt = captured_prompts[0]

        assert "Summarize the following text" in prompt
        assert "3-5 bullet points" in prompt
        # Verify truncation - prompt should not contain all 5000 A's
        assert prompt.count("A") < 5000
        # Should be truncated to MAX_PROMPT_LENGTH (4000) chars
        from src.test_runner import MAX_PROMPT_LENGTH
        assert prompt.count("A") <= MAX_PROMPT_LENGTH

    @pytest.mark.asyncio
    async def test_custom_prompt_template(self):
        """Test that custom prompt template is used correctly"""
        test_file = Path("test.pdf")
        test_model = "test-model"

        # Create test runner with custom prompt template
        custom_template = "Please analyze this document: {pdf_text}"
        custom_runner = TestRunner(self.mock_client, self.mock_pdf_processor, custom_template)

        # Mock PDF processor to return test text
        test_text = "Sample PDF content"
        self.mock_pdf_processor.extract_text.return_value = test_text

        # Capture the prompt sent to API
        captured_prompts = []
        async def capture_completion(model, prompt):
            captured_prompts.append(prompt)
            return {
                "success": True,
                "content": "Analysis result",
                "tokens_used": 50,
                "response_time": 1.0
            }

        self.mock_client.get_completion = capture_completion

        callback_results = []
        async def mock_callback(result: TestResult):
            callback_results.append(result)

        # Execute test
        await custom_runner._run_single_test(test_file, test_model, mock_callback)

        # Verify custom template was used
        assert len(captured_prompts) == 1
        prompt = captured_prompts[0]
        assert prompt == "Please analyze this document: Sample PDF content"
        assert "Summarize the following text" not in prompt  # Default template not used
