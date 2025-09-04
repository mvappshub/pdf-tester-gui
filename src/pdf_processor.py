# src/pdf_processor.py
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import os

import PyPDF2

@dataclass
class PDFInfo:
    pages: int
    size_mb: float

class PDFProcessor:
    def get_pdf_info(self, file_path: Path) -> PDFInfo:
        """Gets page count and file size for a PDF."""
        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        size_mb = os.path.getsize(file_path) / (1024 * 1024)

        try:
            with open(file_path, "rb") as f:
                reader = PyPDF2.PdfReader(f)
                pages = len(reader.pages)
            return PDFInfo(pages=pages, size_mb=size_mb)
        except Exception as e:
            # Don't mask errors - let caller handle corrupted PDFs
            raise ValueError(f"Failed to read PDF {file_path.name}: {e}") from e

    def extract_text(self, file_path: Path, max_pages: int = 5) -> str:
        """Extracts text from the first few pages of a PDF."""
        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        text = ""
        try:
            with open(file_path, "rb") as f:
                reader = PyPDF2.PdfReader(f)
                num_pages_to_read = min(len(reader.pages), max_pages)
                for i in range(num_pages_to_read):
                    page = reader.pages[i]
                    text += page.extract_text() or ""
                    text += "\n\n--- Page Break ---\n\n"
            return text
        except Exception as e:
            # Don't mask errors - let caller handle extraction failures
            raise ValueError(f"Failed to extract text from PDF {file_path.name}: {e}") from e