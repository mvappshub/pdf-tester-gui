#!/usr/bin/env python3
"""
Minimální test GUI pro ověření zobrazování výsledků
"""
import flet as ft
import asyncio
from pathlib import Path
from src.test_runner import TestRunner
from src.openrouter_client import OpenRouterClient
from src.pdf_processor import PDFProcessor

class SimpleTestGUI:
    def __init__(self, page: ft.Page):
        self.page = page
        self.page.title = "PDF Tester - Simple Test"
        self.page.window_width = 800
        self.page.window_height = 600
        
        # Results storage
        self.results = []
        
        # UI components
        self.file_picker = ft.FilePicker(on_result=self.on_file_picked)
        self.page.overlay.append(self.file_picker)
        
        self.status_text = ft.Text("Vyberte PDF soubor...")
        self.results_list = ft.ListView(expand=True, spacing=10)
        
        # Buttons
        self.pick_button = ft.ElevatedButton(
            "Vybrat PDF soubor",
            on_click=lambda _: self.file_picker.pick_files(
                dialog_title="Vyberte PDF soubor",
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["pdf"]
            )
        )
        
        self.test_button = ft.ElevatedButton(
            "Spustit test",
            on_click=self.run_test,
            disabled=True
        )
        
        # Layout
        self.page.add(
            ft.Column([
                ft.Row([self.pick_button, self.test_button]),
                self.status_text,
                ft.Divider(),
                ft.Text("Výsledky:", style=ft.TextThemeStyle.HEADLINE_SMALL),
                self.results_list
            ])
        )
        
        self.selected_file = None
    
    def on_file_picked(self, e: ft.FilePickerResultEvent):
        if e.files:
            self.selected_file = Path(e.files[0].path)
            self.status_text.value = f"Vybrán soubor: {self.selected_file.name}"
            self.test_button.disabled = False
            self.page.update()
    
    async def run_test(self, e):
        if not self.selected_file:
            return
            
        self.test_button.disabled = True
        self.status_text.value = "Zpracovávám..."
        self.page.update()
        
        try:
            # Initialize components
            client = OpenRouterClient()
            processor = PDFProcessor()
            runner = TestRunner(client, processor)
            
            # Callback for results
            async def on_result(result):
                print(f"Test result: {result.success}")
                
                # Add result to UI
                if result.success:
                    tracks_count = len(result.json_result.get('tracks', []))
                    album_title = result.json_result.get('album_title', 'Unknown')
                    
                    result_card = ft.Card(
                        content=ft.Container(
                            content=ft.Column([
                                ft.Text(f"✅ {result.file_path.name}", weight=ft.FontWeight.BOLD),
                                ft.Text(f"Album: {album_title}"),
                                ft.Text(f"Tracky: {tracks_count}"),
                                ft.Text(f"Model: {result.model}"),
                                ft.Text(f"Tokeny: {result.tokens_used}"),
                                ft.Text(f"Čas: {result.response_time:.2f}s"),
                            ]),
                            padding=10
                        )
                    )
                else:
                    result_card = ft.Card(
                        content=ft.Container(
                            content=ft.Column([
                                ft.Text(f"❌ {result.file_path.name}", weight=ft.FontWeight.BOLD),
                                ft.Text(f"Chyba: {result.error}"),
                                ft.Text(f"Model: {result.model}"),
                            ]),
                            padding=10
                        )
                    )
                
                self.results_list.controls.append(result_card)
                self.status_text.value = f"Dokončeno: {len(self.results_list.controls)} výsledků"
                self.page.update()
            
            # Run test
            await runner.run_tests_on_files(
                [self.selected_file],
                ['mistralai/mistral-7b-instruct:free'],
                on_result,
                concurrency=1
            )
            
            self.status_text.value = "Test dokončen!"
            
        except Exception as ex:
            self.status_text.value = f"Chyba: {ex}"
            print(f"Error: {ex}")
        
        self.test_button.disabled = False
        self.page.update()

def main(page: ft.Page):
    SimpleTestGUI(page)

if __name__ == "__main__":
    ft.app(target=main)
