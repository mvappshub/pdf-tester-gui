import pytest
from pathlib import Path
import tempfile
import os
from unittest.mock import patch, mock_open, Mock

from src.pdf_processor import PDFProcessor, PDFInfo


class TestPDFProcessor:
    def setup_method(self):
        self.processor = PDFProcessor()

    def test_get_pdf_info_file_not_found(self):
        """Test get_pdf_info with non-existent file"""
        non_existent_path = Path("non_existent_file.pdf")
        
        with pytest.raises(FileNotFoundError, match="File not found"):
            self.processor.get_pdf_info(non_existent_path)

    def test_get_pdf_info_valid_file(self):
        """Test get_pdf_info with valid PDF file"""
        # Create temporary file to simulate PDF
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp_file:
            tmp_file.write(b"fake pdf content for size test")
            tmp_path = Path(tmp_file.name)
        
        try:
            # Mock PyPDF2.PdfReader to simulate valid PDF with 3 pages
            with patch('src.pdf_processor.PyPDF2.PdfReader') as mock_reader:
                mock_reader.return_value.pages = [None, None, None]  # 3 pages
                
                result = self.processor.get_pdf_info(tmp_path)
                
                assert isinstance(result, PDFInfo)
                assert result.pages == 3
                assert result.size_mb > 0  # Should have some size
        finally:
            os.unlink(tmp_path)

    def test_get_pdf_info_corrupted_pdf(self):
        """Test get_pdf_info with corrupted PDF that PyPDF2 can't read"""
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp_file:
            tmp_file.write(b"not a real pdf content")
            tmp_path = Path(tmp_file.name)

        try:
            # Mock PyPDF2.PdfReader to raise exception (corrupted PDF)
            with patch('src.pdf_processor.PyPDF2.PdfReader', side_effect=Exception("Corrupted PDF")):
                # Should raise ValueError, not return PDFInfo with 0 pages
                with pytest.raises(ValueError, match="Failed to read PDF"):
                    self.processor.get_pdf_info(tmp_path)
        finally:
            os.unlink(tmp_path)

    def test_extract_text_file_not_found(self):
        """Test extract_text with non-existent file"""
        non_existent_path = Path("non_existent_file.pdf")
        
        with pytest.raises(FileNotFoundError, match="File not found"):
            self.processor.extract_text(non_existent_path)

    def test_extract_text_valid_pdf(self):
        """Test extract_text with valid PDF"""
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp_file:
            tmp_path = Path(tmp_file.name)

        try:
            # Mock PyPDF2.PdfReader and pages
            with patch('src.pdf_processor.PyPDF2.PdfReader') as mock_reader:
                # Create mock pages with extract_text method
                mock_page1 = Mock()
                mock_page1.extract_text.return_value = 'Page 1 content'
                mock_page2 = Mock()
                mock_page2.extract_text.return_value = 'Page 2 content'
                mock_reader.return_value.pages = [mock_page1, mock_page2]

                result = self.processor.extract_text(tmp_path, max_pages=2)

                assert "Page 1 content" in result
                assert "Page 2 content" in result
                assert "--- Page Break ---" in result
        finally:
            os.unlink(tmp_path)

    def test_extract_text_max_pages_limit(self):
        """Test extract_text respects max_pages parameter"""
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp_file:
            tmp_path = Path(tmp_file.name)

        try:
            # Mock PDF with 5 pages, but limit to 2
            with patch('src.pdf_processor.PyPDF2.PdfReader') as mock_reader:
                mock_pages = []
                for i in range(5):
                    page = Mock()
                    page.extract_text.return_value = f'Page {i+1} content'
                    mock_pages.append(page)
                mock_reader.return_value.pages = mock_pages

                result = self.processor.extract_text(tmp_path, max_pages=2)

                assert "Page 1 content" in result
                assert "Page 2 content" in result
                assert "Page 3 content" not in result  # Should not include page 3+
        finally:
            os.unlink(tmp_path)

    def test_extract_text_empty_pages(self):
        """Test extract_text with pages that return empty/None text"""
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp_file:
            tmp_path = Path(tmp_file.name)

        try:
            with patch('src.pdf_processor.PyPDF2.PdfReader') as mock_reader:
                # Mock page that returns None (empty extraction)
                mock_page = Mock()
                mock_page.extract_text.return_value = None
                mock_reader.return_value.pages = [mock_page]

                result = self.processor.extract_text(tmp_path, max_pages=1)

                assert "--- Page Break ---" in result  # Should still have page break
                assert len(result.strip()) > 0  # Should not be completely empty

                # However, this should be considered a failure case in real usage
                # because no actual content was extracted (only page breaks)
                actual_content = result.replace("--- Page Break ---", "").strip()
                assert len(actual_content) == 0  # No real content extracted
        finally:
            os.unlink(tmp_path)

    def test_extract_text_requires_real_content(self):
        """Test that extraction with real content is distinguishable from empty pages"""
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp_file:
            tmp_path = Path(tmp_file.name)

        try:
            with patch('src.pdf_processor.PyPDF2.PdfReader') as mock_reader:
                # Mock pages: one empty, one with content
                mock_empty_page = Mock()
                mock_empty_page.extract_text.return_value = None

                mock_content_page = Mock()
                mock_content_page.extract_text.return_value = "Track 1: Song Title"

                mock_reader.return_value.pages = [mock_empty_page, mock_content_page]

                result = self.processor.extract_text(tmp_path, max_pages=2)

                # Should have page breaks
                assert "--- Page Break ---" in result

                # Should have real content from second page
                assert "Track 1: Song Title" in result

                # Real content should be distinguishable from just page breaks
                actual_content = result.replace("--- Page Break ---", "").strip()
                assert len(actual_content) > 0  # Has real content
                assert "Track 1: Song Title" in actual_content
        finally:
            os.unlink(tmp_path)

    def test_extract_text_exception_handling(self):
        """Test extract_text handles PyPDF2 exceptions by raising ValueError"""
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp_file:
            tmp_path = Path(tmp_file.name)

        try:
            # Mock PyPDF2.PdfReader to raise exception
            with patch('src.pdf_processor.PyPDF2.PdfReader', side_effect=Exception("PDF read error")):
                # Should raise ValueError, not return error string
                with pytest.raises(ValueError, match="Failed to extract text from PDF"):
                    self.processor.extract_text(tmp_path)
        finally:
            os.unlink(tmp_path)
