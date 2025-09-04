import pytest
from unittest.mock import Mock, patch
from pathlib import Path

from gui_app import GuiApp
from src.pdf_processor import PDFInfo


class TestGuiErrorHandling:
    def setup_method(self):
        self.app = GuiApp()
        # Mock the page to avoid Flet dependencies
        self.app.page = Mock()
        self.app.files_list = Mock()
        self.app.files_list.controls = []
        self.app.run_tests_btn = Mock()

    def test_file_picker_handles_corrupted_pdf_gracefully(self):
        """Test that GUI handles corrupted PDF files gracefully"""
        # Mock file picker event with one valid and one corrupted PDF
        mock_event = Mock()
        mock_event.files = [
            Mock(path="/path/to/valid.pdf"),
            Mock(path="/path/to/corrupted.pdf")
        ]
        
        # Mock PDF processor responses
        with patch.object(self.app.pdf_processor, 'get_pdf_info') as mock_get_info:
            # First call succeeds, second raises ValueError
            mock_get_info.side_effect = [
                PDFInfo(pages=5, size_mb=1.2),
                ValueError("Failed to read PDF corrupted.pdf: Invalid PDF structure")
            ]
            
            # Mock notify method to capture notifications
            self.app.notify = Mock()
            
            # Execute file picker callback
            self.app._on_pick_files(mock_event)
            
            # Verify that both files are processed
            assert len(self.app.files_list.controls) == 2
            
            # Verify error notification is shown
            self.app.notify.assert_called_once()
            call_args = self.app.notify.call_args
            assert "některé s chybami" in call_args[0][0]
            assert call_args[1]["ok"] is False  # Error notification

    def test_file_picker_success_notification(self):
        """Test that GUI shows success notification when all PDFs are valid"""
        mock_event = Mock()
        mock_event.files = [Mock(path="/path/to/valid.pdf")]
        
        with patch.object(self.app.pdf_processor, 'get_pdf_info') as mock_get_info:
            mock_get_info.return_value = PDFInfo(pages=3, size_mb=0.8)
            self.app.notify = Mock()
            
            self.app._on_pick_files(mock_event)
            
            # Verify success notification
            self.app.notify.assert_called_once()
            call_args = self.app.notify.call_args
            assert "Vybráno 1 souborů" in call_args[0][0]
            assert call_args[1]["ok"] is True  # Success notification

    def test_run_button_state_management(self):
        """Test that run button state is properly managed"""
        # Initially should be disabled (no files, no models)
        self.app._update_run_button_state()
        assert self.app.run_tests_btn.disabled is True
        
        # Add files but no models - still disabled
        self.app.pdf_files = [Path("test.pdf")]
        self.app.selected_models = set()
        self.app._update_run_button_state()
        assert self.app.run_tests_btn.disabled is True
        
        # Add models but no files - still disabled
        self.app.pdf_files = []
        self.app.selected_models = {"model1"}
        self.app._update_run_button_state()
        assert self.app.run_tests_btn.disabled is True
        
        # Both files and models - should be enabled
        self.app.pdf_files = [Path("test.pdf")]
        self.app.selected_models = {"model1"}
        self.app._update_run_button_state()
        assert self.app.run_tests_btn.disabled is False
