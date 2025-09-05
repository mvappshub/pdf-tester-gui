# File: gui_app.py
from __future__ import annotations
import asyncio
import json
from dataclasses import dataclass
from pathlib import Path
from typing import List, Set, Dict, Any, Optional

import flet as ft
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

from src.openrouter_client import OpenRouterClient
from src.pdf_processor import PDFProcessor, PDFInfo
from src.test_runner import TestRunner, TestResult
from src.config import config  # existující modul z projektu


def _mmss(seconds: int) -> str:
    if seconds is None or not isinstance(seconds, int) or seconds < 0:
        return "00:00"
    m, s = divmod(seconds, 60)
    return f"{m:02d}:{s:02d}"


@dataclass
class SideRow:
    id: int
    file_name: str
    model: str
    ok: bool
    side: str
    duration: str
    tracks_count: int
    result_index: int
    album: Dict[str, Any]


class GuiApp:
    # --- runtime state ---
    page: ft.Page
    client: OpenRouterClient
    pdf_processor: PDFProcessor
    test_runner: TestRunner

    available_models: List[str]
    selected_models: Set[str]
    pdf_files: List[Path]

    # výsledky a agregované řádky stran
    results_store: List[TestResult]
    side_rows: List[SideRow]
    filtered_side_rows: List[SideRow]
    selected_side_row: Optional[SideRow]

    # --- UI controls (type-safe pro Pylance) ---
    # Tabs
    tabs: ft.Tabs
    results_tab_container: ft.Container
    settings_tab_container: ft.Container

    # SETTINGS
    files_list: ft.ListView
    models_list: ft.Column
    pick_files_btn: ft.ElevatedButton
    run_tests_btn: ft.ElevatedButton
    progress_bar: ft.ProgressBar

    # RESULTS – filters
    search_field: ft.TextField
    status_filter: ft.Dropdown
    side_filter: ft.Dropdown

    # RESULTS – tables & detail
    summary_table: ft.DataTable
    detail_table: ft.DataTable
    json_text: ft.TextField

    def __init__(self) -> None:
        self.client = OpenRouterClient()
        self.pdf_processor = PDFProcessor()
        self.test_runner = TestRunner(self.client, self.pdf_processor, config.get_prompt_template())

        self.available_models = []
        self.selected_models = set(config.get_default_models())
        self.pdf_files = []

        self.results_store = []
        self.side_rows = []
        self.filtered_side_rows = []
        self.selected_side_row = None

    # -------------------- BOOT --------------------
    def main(self, page: ft.Page):
        self.page = page
        self.page.title = "Vinyl Cutting Sheets – Extractor"
        self.page.vertical_alignment = ft.MainAxisAlignment.START
        self.page.horizontal_alignment = ft.CrossAxisAlignment.STRETCH
        self.page.theme = ft.Theme(color_scheme_seed="blue")
        width, height = config.get_window_size()
        self.page.window.width = width
        self.page.window.height = height

        self.build_ui()
        self.page.add(self.tabs)
        self.page.run_task(self.init_models)

    # -------------------- HELPERS --------------------
    def notify(self, text: str, *, ok: bool = True) -> None:
        self.page.open(
            ft.SnackBar(
                content=ft.Text(text),
                bgcolor=ft.Colors.GREEN_400 if ok else ft.Colors.RED_400,
            )
        )

    # -------------------- UI BUILD --------------------
    def build_ui(self) -> None:
        # Build both tabs once; update content dynamically
        self.results_tab_container = ft.Container(self._build_results_view(), padding=10, expand=True)
        self.settings_tab_container = ft.Container(self._build_settings_view(), padding=10, expand=True)

        self.tabs = ft.Tabs(
            selected_index=0,  # Výsledky jako výchozí
            tabs=[
                ft.Tab(text="Výsledky", content=self.results_tab_container),
                ft.Tab(text="Nastavení a spuštění", content=self.settings_tab_container),
            ],
            expand=True,
        )

    # ----- SETTINGS VIEW -----
    def _build_settings_view(self) -> ft.Control:
        # File picker
        file_picker = ft.FilePicker(on_result=self._on_pick_files)
        self.page.overlay.append(file_picker)

        self.pick_files_btn = ft.ElevatedButton(
            "Vybrat PDF soubory",
            icon=ft.Icons.ATTACH_FILE,
            on_click=lambda _: file_picker.pick_files(allow_multiple=True, allowed_extensions=["pdf"]),
        )

        # selected files
        self.files_list = ft.ListView(spacing=8, expand=False, height=150)

        # models list
        self.models_list = ft.Column(scroll=ft.ScrollMode.AUTO, height=250)

        # run + progress
        self.run_tests_btn = ft.ElevatedButton(
            "Spustit zpracování",
            icon=ft.Icons.PLAY_ARROW,
            on_click=lambda _: self.page.run_task(self.run_tests),
            disabled=True,
        )
        self.progress_bar = ft.ProgressBar(value=0, visible=False)

        # prompt settings
        settings_btn = ft.ElevatedButton("Nastavení promptu", icon=ft.Icons.SETTINGS, on_click=self._open_prompt_settings)

        models_card = ft.Card(
            content=ft.Container(
                content=ft.Column(
                    [
                        ft.Row(
                            [
                                ft.Icon(ft.Icons.HUB_OUTLINED),
                                ft.Text("Modely (OpenRouter)", weight=ft.FontWeight.BOLD),
                                ft.ElevatedButton(
                                    "Načíst modely",
                                    icon=ft.Icons.REFRESH,
                                    on_click=lambda _: self.page.run_task(self.init_models),
                                ),
                            ],
                            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        ),
                        ft.Container(
                            self.models_list,
                            border=ft.border.all(1, ft.Colors.GREY_300),
                            border_radius=8,
                            padding=10,
                        ),
                    ],
                    spacing=12,
                ),
                padding=16,
                border_radius=12,
            )
        )

        return ft.Column(
            [
                ft.Text("Vstupy a konfigurace", weight=ft.FontWeight.BOLD, size=18),
                ft.Row([self.pick_files_btn, self.run_tests_btn, settings_btn], spacing=10),
                ft.Text("Vybrané soubory:", weight=ft.FontWeight.BOLD),
                ft.Container(self.files_list, border=ft.border.all(1, ft.Colors.GREY_300), border_radius=8, padding=10),
                models_card,
                self.progress_bar,
            ],
            spacing=15,
            expand=True,
        )

    # ----- RESULTS VIEW -----
    def _build_results_view(self) -> ft.Control:
        # Filters
        self.search_field = ft.TextField(label="Hledat (název souboru)", on_change=lambda _: self._apply_filters())
        self.status_filter = ft.Dropdown(
            label="Stav",
            value="ALL",
            options=[ft.dropdown.Option("ALL"), ft.dropdown.Option("OK"), ft.dropdown.Option("ERROR")],
            on_change=lambda _: self._apply_filters(),
            width=140,
        )
        self.side_filter = ft.Dropdown(
            label="Strana",
            value="ALL",
            options=[ft.dropdown.Option(x) for x in ["ALL", "A", "B", "C", "D", "E", "F", "G", "H"]],
            on_change=lambda _: self._apply_filters(),
            width=140,
        )

        # Summary table (všechny strany všech výsledků)
        self.summary_table = ft.DataTable(
            columns=[
                ft.DataColumn(ft.Text("PDF soubor")),
                ft.DataColumn(ft.Text("Model")),
                ft.DataColumn(ft.Text("Stav")),
                ft.DataColumn(ft.Text("Strana")),
                ft.DataColumn(ft.Text("Délka strany")),
                ft.DataColumn(ft.Text("Tracks")),
                ft.DataColumn(ft.Text("Akce")),
            ],
            rows=[],
        )

        # Detail area: tabs (Tracks / JSON)
        self.detail_table = ft.DataTable(
            columns=[
                ft.DataColumn(ft.Text("Position")),
                ft.DataColumn(ft.Text("Title")),
                ft.DataColumn(ft.Text("Duration (sec)")),
                ft.DataColumn(ft.Text("Duration (mm:ss)")),
            ],
            rows=[],
        )
        self.json_text = ft.TextField(multiline=True, min_lines=10, max_lines=24, read_only=True, expand=True)

        detail_tabs = ft.Tabs(
            selected_index=0,
            tabs=[
                ft.Tab(text="Skladby", content=ft.Container(self.detail_table, padding=8, expand=True)),
                ft.Tab(text="JSON", content=ft.Container(self.json_text, padding=8, expand=True)),
            ],
            expand=True,
        )

        return ft.Column(
            [
                ft.Text("Výsledky zpracování", weight=ft.FontWeight.BOLD, size=18),
                ft.Row([self.search_field, self.status_filter, self.side_filter], spacing=10),
                ft.Container(
                    self.summary_table,
                    height=300,
                    border=ft.border.all(1, ft.Colors.GREY_300),
                    border_radius=8,
                    padding=8,
                ),
                ft.Text("Detail vybrané strany", weight=ft.FontWeight.BOLD),
                ft.Container(
                    detail_tabs,
                    expand=True,
                    border=ft.border.all(1, ft.Colors.GREY_300),
                    border_radius=8,
                ),
            ],
            spacing=10,
            expand=True,
        )

    # -------------------- MODELS & FILES --------------------
    async def init_models(self) -> None:
        self.notify("Načítám modely z OpenRouter...", ok=True)
        try:
            self.available_models = await self.client.list_models_async()
            self.available_models.sort()
            self.notify("Modely úspěšně načteny.", ok=True)
        except Exception as e:
            self.notify(f"Načtení modelů selhalo: {e}", ok=False)
            return

        self.models_list.controls.clear()
        for model_name in self.available_models:
            cb = ft.Checkbox(
                label=model_name,
                value=(model_name in self.selected_models),
                data=model_name,
                on_change=self._on_checkbox_changed,
            )
            self.models_list.controls.append(cb)
        self._update_run_button_state()
        self.page.update()

    def _update_run_button_state(self) -> None:
        self.run_tests_btn.disabled = not self.pdf_files or not self.selected_models
        self.page.update()

    def _on_checkbox_changed(self, e: ft.ControlEvent):
        model_name = str(e.control.data)
        if bool(e.control.value):
            self.selected_models.add(model_name)
        else:
            self.selected_models.discard(model_name)
        self._update_run_button_state()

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
                self.files_list.controls.append(ft.Text(f"{p.name} ({info.pages} str. {info.size_mb:.2f} MB)"))
            except Exception as ex:
                has_errors = True
                self.files_list.controls.append(ft.Text(f"Chyba při čtení {p.name}: {ex}", color=ft.Colors.RED))
        self._update_run_button_state()
        self.page.update()
        if has_errors:
            self.notify(f"Vybráno {len(self.pdf_files)} souborů, některé s chybami.", ok=False)
        else:
            self.notify(f"Vybráno {len(self.pdf_files)} souborů.", ok=True)

    # -------------------- RESULTS AGGREGATION --------------------
    def _album_from_result(self, r: TestResult) -> Optional[Dict[str, Any]]:
        if r.json_result and isinstance(r.json_result, dict):
            return r.json_result
        try:
            if r.response:
                return json.loads(r.response)
        except Exception:
            return None
        return None

    def _rebuild_side_rows(self) -> None:
        """
        Přepočítá plochý seznam řádků (jedna strana = jeden řádek) napříč všemi výsledky.
        """
        rows: List[SideRow] = []
        rid = 0
        for idx, r in enumerate(self.results_store):
            album = self._album_from_result(r)
            if not album:
                continue
            ok = bool(r.success)
            tracks: List[Dict[str, Any]] = list(album.get("tracks", []))
            side_lengths: Dict[str, Optional[str]] = dict(album.get("side_lengths", {}))
            file_name = r.file_path.name
            model = r.model

            # zjistíme, které strany jsou přítomné
            all_sides = ["A", "B", "C", "D", "E", "F", "G", "H"]
            present: List[str] = []
            for s in all_sides:
                if any(t.get("side") == s for t in tracks) or side_lengths.get(s):
                    present.append(s)
            # vytvoř řádky
            for s in present:
                cnt = sum(1 for t in tracks if t.get("side") == s)
                dur = side_lengths.get(s)
                if not dur:
                    sec_sum = sum(int(t.get("length_seconds") or 0) for t in tracks if t.get("side") == s)
                    dur = _mmss(sec_sum)
                rows.append(
                    SideRow(
                        id=rid,
                        file_name=file_name,
                        model=model,
                        ok=ok,
                        side=s,
                        duration=dur or "",
                        tracks_count=cnt,
                        result_index=idx,
                        album=album,
                    )
                )
                rid += 1

        self.side_rows = rows
        self._apply_filters(recompute=False)

    def _apply_filters(self, recompute: bool = False) -> None:
        if recompute:
            self._rebuild_side_rows()

        # text filter podle názvu souboru
        q = (self.search_field.value or "").strip().lower() if hasattr(self, "search_field") else ""
        status = self.status_filter.value if hasattr(self, "status_filter") else "ALL"
        side = self.side_filter.value if hasattr(self, "side_filter") else "ALL"

        filtered: List[SideRow] = []
        for sr in self.side_rows:
            if q and q not in sr.file_name.lower():
                continue
            if status == "OK" and not sr.ok:
                continue
            if status == "ERROR" and sr.ok:
                continue
            if side != "ALL" and sr.side != side:
                continue
            filtered.append(sr)

        self.filtered_side_rows = filtered
        self._refresh_summary_table()

    # -------------------- TABLE RENDERING --------------------
    def _refresh_summary_table(self) -> None:
        self.summary_table.rows.clear()

        def make_on_select(srow: SideRow):
            def _on_select_changed(e: ft.ControlEvent):
                # odznačit ostatní řádky
                for r in self.summary_table.rows:
                    r.selected = False
                # označit aktuální
                row = e.control  # DataRow
                row.selected = True
                self.selected_side_row = srow
                self._render_detail_for_side_row(srow)
                self.page.update()
            return _on_select_changed

        for srow in self.filtered_side_rows:
            status_text = "OK" if srow.ok else "ERROR"
            status_color = ft.Colors.GREEN if srow.ok else ft.Colors.RED

            def _save_json_closure(sr: SideRow):
                def _save_json(_):
                    album = sr.album
                    out_dir = Path.cwd() / "output"
                    out_dir.mkdir(parents=True, exist_ok=True)
                    safe_model = sr.model.replace("/", "_")
                    out_path = out_dir / f"{Path(sr.file_name).stem}.{safe_model}.json"
                    out_path.write_text(json.dumps(album, ensure_ascii=False, indent=2), encoding="utf-8")
                    self.notify(f"Uloženo: {out_path.name}")
                return _save_json

            # tlačítko "Uložit" v akci
            actions = ft.Row([ft.TextButton("Uložit JSON", on_click=_save_json_closure(srow))])

            self.summary_table.rows.append(
                ft.DataRow(
                    selected=False,
                    on_select_changed=make_on_select(srow),
                    cells=[
                        ft.DataCell(ft.Text(srow.file_name)),
                        ft.DataCell(ft.Text(srow.model)),
                        ft.DataCell(ft.Text(status_text, color=status_color)),
                        ft.DataCell(ft.Text(srow.side)),
                        ft.DataCell(ft.Text(srow.duration)),
                        ft.DataCell(ft.Text(str(srow.tracks_count))),
                        ft.DataCell(actions),
                    ],
                )
            )

        # zachovat dříve vybraný řádek, pokud existuje
        if self.selected_side_row:
            target_id = self.selected_side_row.id
            for i, r in enumerate(self.filtered_side_rows):
                if r.id == target_id:
                    if i < len(self.summary_table.rows):
                        self.summary_table.rows[i].selected = True
                        self._render_detail_for_side_row(r)
                    break
        else:
            # když nic není vybráno, vyber 1. řádek
            if self.summary_table.rows:
                self.summary_table.rows[0].selected = True
                self.selected_side_row = self.filtered_side_rows[0]
                self._render_detail_for_side_row(self.selected_side_row)

        self.page.update()

    def _render_detail_for_side_row(self, sr: SideRow) -> None:
        self.detail_table.rows.clear()

        # naplnění detailu skladeb pro danou stranu
        tracks: List[Dict[str, Any]] = list(sr.album.get("tracks", []))
        side_tracks = [t for t in tracks if t.get("side") == sr.side]
        side_tracks.sort(key=lambda x: int(x.get("position") or 0))

        for t in side_tracks:
            sec = int(t.get("length_seconds") or 0)
            self.detail_table.rows.append(
                ft.DataRow(
                    cells=[
                        ft.DataCell(ft.Text(str(t.get("position") or ""))),
                        ft.DataCell(ft.Text(str(t.get("title") or ""))),
                        ft.DataCell(ft.Text(str(sec))),
                        ft.DataCell(ft.Text(_mmss(sec))),
                    ]
                )
            )

        # JSON tab – celý album JSON (nebo klidně můžeš omezit jen na danou stranu)
        self.json_text.value = json.dumps(sr.album, ensure_ascii=False, indent=2)

    # -------------------- PROMPT SETTINGS --------------------
    def _open_prompt_settings(self, e):
        current_prompt = config.get_prompt_template()

        prompt_field = ft.TextField(
            label="Prompt šablona",
            value=current_prompt,
            multiline=True,
            min_lines=5,
            max_lines=16,
            expand=True,
            helper_text="Použij {pdf_text} pro text z PDF a {source_path} pro cestu k souboru",
        )

        def save_prompt(_):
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
            self.notify("Prompt uložen.", ok=True)

        def cancel(_):
            self.page.close(dialog)

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Nastavení promptu"),
            content=ft.Container(content=prompt_field, width=700, height=380),
            actions=[ft.TextButton("Zrušit", on_click=cancel), ft.ElevatedButton("Uložit", on_click=save_prompt)],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self.page.open(dialog)

    # -------------------- RUN --------------------
    async def run_tests(self):
        if not self.pdf_files or not self.selected_models:
            self.notify("Nejprve vyberte soubory a modely.", ok=False)
            return

        self.tabs.selected_index = 0  # přepni na „Výsledky“
        self.page.update()

        self.run_tests_btn.disabled = True
        self.progress_bar.visible = True
        self.results_store.clear()
        self.side_rows.clear()
        self.filtered_side_rows.clear()
        self.selected_side_row = None
        self.summary_table.rows.clear()
        self.detail_table.rows.clear()
        self.json_text.value = ""
        self.page.update()

        total_tests = len(self.pdf_files) * len(self.selected_models)
        completed_tests = 0

        async def on_result_callback(result: TestResult):
            nonlocal completed_tests
            self.results_store.append(result)

            # přepočti agregaci a překresli tabulky
            self._rebuild_side_rows()

            completed_tests += 1
            # progress bar je v settings záložce; necháme notifikace
            self.notify(f"Hotovo {completed_tests}/{total_tests}", ok=True)
            self.page.update()

        await self.test_runner.run_tests_on_files(
            self.pdf_files, list(self.selected_models), on_result_callback, concurrency=3
        )

        self.progress_bar.visible = False
        self.run_tests_btn.disabled = False
        self.page.update()
        self.notify("Zpracování dokončeno!", ok=True)


if __name__ == "__main__":
    ft.app(target=GuiApp().main)
