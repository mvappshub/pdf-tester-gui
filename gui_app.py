from __future__ import annotations
import asyncio
from pathlib import Path
from typing import List, Set

import flet as ft
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()
from src.openrouter_client import OpenRouterClient
from src.pdf_processor import PDFProcessor, PDFInfo
from src.test_runner import TestRunner, TestResult
from src.config import config

class GuiApp:
    # Declare types for UI elements in the class body
    page: ft.Page
    client: OpenRouterClient
    pdf_processor: PDFProcessor
    test_runner: TestRunner
    models_list: ft.Column  # Changed from Dropdown to Column for Checkboxes
    files_list: ft.ListView
    pick_files_btn: ft.ElevatedButton
    run_tests_btn: ft.ElevatedButton
    progress_bar: ft.ProgressBar
    results_table: ft.DataTable
    layout: ft.Column

    def __init__(self) -> None:
        # Initialize clients and state
        self.client = OpenRouterClient()
        self.pdf_processor = PDFProcessor()
        self.test_runner = TestRunner(self.client, self.pdf_processor, config.get_prompt_template())

        self.available_models: List[str] = []
        self.selected_models: Set[str] = set(config.get_default_models())
        self.pdf_files: List[Path] = []

    def main(self, page: ft.Page):
        self.page = page
        self.page.title = "PDF Content Tester"
        self.page.vertical_alignment = ft.MainAxisAlignment.START
        self.page.horizontal_alignment = ft.CrossAxisAlignment.STRETCH
        self.page.theme = ft.Theme(color_scheme_seed="blue")
        width, height = config.get_window_size()
        self.page.window.width = width
        self.page.window.height = height

        self.build()
        self.page.add(self.layout)
        self.page.run_task(self.init_models)

    def notify(self, text: str, *, ok: bool = True) -> None:
        self.page.open(
            ft.SnackBar(content=ft.Text(text),
                        bgcolor=ft.Colors.GREEN_400 if ok else ft.Colors.RED_400)
        )

    def _open_prompt_settings(self, e):
        """Open prompt settings dialog."""
        current_prompt = config.get_prompt_template()

        prompt_field = ft.TextField(
            label="Prompt šablona",
            value=current_prompt,
            multiline=True,
            min_lines=5,
            max_lines=10,
            expand=True,
            helper_text="Použijte {pdf_text} jako placeholder pro text z PDF"
        )

        def save_prompt(e):
            new_prompt = (prompt_field.value or "").strip()
            if not new_prompt:
                self.notify("Prompt nemůže být prázdný!", ok=False)
                return
            if "{pdf_text}" not in new_prompt:
                self.notify("Prompt musí obsahovat {pdf_text} placeholder!", ok=False)
                return

            config.set_prompt_template(new_prompt)
            self.test_runner.prompt_template = new_prompt
            self.page.close(dialog)
            self.notify("Prompt úspěšně uložen!", ok=True)

        def cancel(e):
            self.page.close(dialog)

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Nastavení promptu"),
            content=ft.Container(
                content=prompt_field,
                width=500,
                height=300
            ),
            actions=[
                ft.TextButton("Zrušit", on_click=cancel),
                ft.ElevatedButton("Uložit", on_click=save_prompt),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )

        self.page.open(dialog)

    def build(self):
        # --- File Picker Setup ---
        file_picker = ft.FilePicker(on_result=self._on_pick_files)
        self.page.overlay.append(file_picker)

        self.pick_files_btn = ft.ElevatedButton(
            "Vybrat PDF soubory",
            icon=ft.Icons.ATTACH_FILE,
            on_click=lambda _: file_picker.pick_files(allow_multiple=True, allowed_extensions=["pdf"]),
        )

        # --- UI Components ---
        self.files_list = ft.ListView(spacing=8, expand=False, height=150)
        
        # --- New Checkbox list for models ---
        self.models_list = ft.Column(scroll=ft.ScrollMode.AUTO, height=250)

        self.progress_bar = ft.ProgressBar(value=0, visible=False)
        self.run_tests_btn = ft.ElevatedButton(
            "Spustit testy",
            icon=ft.Icons.PLAY_ARROW,
            on_click=lambda _: self.page.run_task(self.run_tests),
            disabled=True,
        )

        models_card = ft.Card(
            content=ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ft.Icons.HUB_OUTLINED),
                        ft.Text("Modely", weight=ft.FontWeight.BOLD),
                        ft.ElevatedButton(
                            "Načíst modely",
                            icon=ft.Icons.REFRESH,
                            on_click=lambda _: self.page.run_task(self.init_models),
                        ),
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                    ft.Container(
                        self.models_list,
                        border=ft.border.all(1, ft.Colors.GREY_300),
                        border_radius=8,
                        padding=ft.padding.all(10)
                    ), # Use Checkbox list
                ], spacing=12),
                padding=16,
                border_radius=12,
            )
        )

        self.results_table = ft.DataTable(
            columns=[
                ft.DataColumn(ft.Text("Soubor")),
                ft.DataColumn(ft.Text("Model")),
                ft.DataColumn(ft.Text("Odpověď")),
                ft.DataColumn(ft.Text("Tokeny")),
                ft.DataColumn(ft.Text("Čas (s)")),
            ],
            rows=[],
        )

        # Settings button
        settings_btn = ft.ElevatedButton(
            "Nastavení promptu",
            icon=ft.Icons.SETTINGS,
            on_click=self._open_prompt_settings,
        )

        self.layout = ft.Column(
            [
                ft.Row([self.pick_files_btn, self.run_tests_btn, settings_btn], alignment=ft.MainAxisAlignment.START, spacing=10),
                ft.Text("Vybrané soubory:", weight=ft.FontWeight.BOLD),
                ft.Container(self.files_list, border=ft.border.all(1, ft.Colors.GREY_300), border_radius=8, padding=10),
                models_card,
                self.progress_bar,
                ft.Text("Výsledky:", weight=ft.FontWeight.BOLD),
                ft.Container(ft.Column([self.results_table], scroll=ft.ScrollMode.AUTO, expand=True), expand=True),
            ],
            spacing=15,
            expand=True,
        )

    async def init_models(self) -> None:
        self.notify("Načítám modely z OpenRouter...", ok=True)
        try:
            self.available_models = await self.client.list_models_async()
            self.available_models.sort() # Sort for better UX
            self.notify("Modely úspěšně načteny.", ok=True)
        except Exception as e:
            self.notify(f"Načtení modelů selhalo: {e}", ok=False)
            return

        self.models_list.controls.clear()
        for model_name in self.available_models:
            cb = ft.Checkbox(
                label=model_name,
                value=(model_name in self.selected_models),
                data=model_name, # Store model name in data property
                on_change=self._on_checkbox_changed
            )
            self.models_list.controls.append(cb)
        self.page.update()

    def _update_run_button_state(self):
        """Update the run tests button state based on current selections."""
        self.run_tests_btn.disabled = not self.pdf_files or not self.selected_models

    def _on_checkbox_changed(self, e: ft.ControlEvent):
        model_name = e.control.data
        if e.control.value:
            self.selected_models.add(model_name)
        else:
            self.selected_models.discard(model_name)

        self._update_run_button_state()
        self.page.update()

    def _on_pick_files(self, e: ft.FilePickerResultEvent):
        if not e.files:
            return
        self.pdf_files = [Path(f.path) for f in e.files]
        if self.files_list.controls is not None:
            self.files_list.controls.clear()
        has_errors = False
        for p in self.pdf_files:
            try:
                info: PDFInfo = self.pdf_processor.get_pdf_info(p)
                self.files_list.controls.append(
                    ft.Text(f"{p.name} ({info.pages} str., {info.size_mb:.2f} MB)")
                )
            except Exception as ex:
                has_errors = True
                self.files_list.controls.append(
                    ft.Text(f"Chyba při čtení {p.name}: {ex}", color=ft.Colors.RED)
                )
        self._update_run_button_state()
        self.page.update()
        if has_errors:
            self.notify(f"Vybráno {len(self.pdf_files)} souborů, některé s chybami.", ok=False)
        else:
            self.notify(f"Vybráno {len(self.pdf_files)} souborů.", ok=True)

    async def run_tests(self):
        if not self.pdf_files or not self.selected_models:
            self.notify("Nejprve vyberte soubory a modely.", ok=False)
            return



        self.run_tests_btn.disabled = True
        self.progress_bar.visible = True
        if self.results_table.rows is not None:
            self.results_table.rows.clear()
        self.page.update()

        total_tests = len(self.pdf_files) * len(self.selected_models)
        completed_tests = 0

        async def on_result_callback(result: TestResult):
            nonlocal completed_tests



            if self.results_table.rows is not None:
                # Show error in response column if failed
                response_text = result.response or (f"ERROR: {result.error}" if result.error else "N/A")
                response_color = ft.Colors.RED if not result.success else None

                self.results_table.rows.append(
                    ft.DataRow(cells=[
                        ft.DataCell(ft.Text(result.file_path.name)),
                        ft.DataCell(ft.Text(result.model)),
                        ft.DataCell(ft.Text(response_text,overflow=ft.TextOverflow.ELLIPSIS, color=response_color)),
                        ft.DataCell(ft.Text(str(result.tokens_used))),
                        ft.DataCell(ft.Text(f"{result.response_time:.2f}")),
                    ])
                )
            completed_tests += 1
            self.progress_bar.value = completed_tests / total_tests
            self.page.update()

        await self.test_runner.run_tests_on_files(
            self.pdf_files,
            list(self.selected_models),
            on_result_callback
        )

        self.progress_bar.visible = False
        self.run_tests_btn.disabled = False
        self.page.update()
        self.notify("Testy dokončeny!", ok=True)

if __name__ == "__main__":
    ft.app(target=GuiApp().main)