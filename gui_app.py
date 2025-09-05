# gui_app.py
from __future__ import annotations
import asyncio
import base64
import json
import time
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import List, Set, Dict, Any, Optional, Tuple

import flet as ft
from dotenv import load_dotenv

load_dotenv()

from src.openrouter_client import OpenRouterClient
from src.pdf_processor import PDFProcessor
from src.test_runner import TestRunner, TestResult
from src.config import config

# ---- Optional PDF rendering (PyMuPDF) ----
try:
    import fitz  # type: ignore
    _HAVE_PYMUPDF = True
except Exception:
    fitz = None  # type: ignore
    _HAVE_PYMUPDF = False


def _mmss(seconds: int) -> str:
    if seconds is None or not isinstance(seconds, int) or seconds < 0:
        return "00:00"
    m, s = divmod(seconds, 60)
    return f"{m:02d}:{s:02d}"


def _rows(tbl: ft.DataTable) -> List[ft.DataRow]:
    if tbl.rows is None:
        tbl.rows = []
    return tbl.rows


@dataclass
class AlbumRow:
    id: int
    file_name: str
    model: str
    ok: bool
    sides_count: int
    tracks_total: int
    result_index: int
    album: Dict[str, Any]
    error: Optional[str] = None


@dataclass
class SideRow:
    side: str
    duration: str
    tracks_count: int


class GuiApp:
    page: ft.Page
    client: OpenRouterClient
    pdf_processor: PDFProcessor
    test_runner: TestRunner

    available_models: List[str]
    selected_models: Set[str]
    pdf_files: List[Path]

    results_store: List[TestResult]
    album_rows: List[AlbumRow]
    filtered_album_rows: List[AlbumRow]
    selected_album: Optional[AlbumRow]
    selected_side: Optional[str]

    pdf_page_cache: "OrderedDict[Tuple[str, int, float], str]"
    pdf_cache_limit: int
    viewer_current_file: Optional[Path]
    viewer_current_page: int
    viewer_total_pages: int
    pdf_zoom: float

    save_dir: Optional[Path]
    save_same_dir_switch: ft.Switch

    start_ts: float
    completed: int
    total: int

    tabs: ft.Tabs

    # ZÓNA 1
    search_field_album: ft.TextField
    status_filter_album: ft.Dropdown
    model_filter_album: ft.Dropdown
    sort_field_dd: ft.Dropdown
    sort_dir_dd: ft.Dropdown
    save_all_btn: ft.ElevatedButton
    status_line: ft.Text
    progress_bar: ft.ProgressBar
    albums_table: ft.DataTable

    # ZÓNA 2a
    sides_table: ft.DataTable
    pdf_img: ft.Image
    pdf_prev_btn: ft.IconButton
    pdf_next_btn: ft.IconButton
    pdf_zoom_out_btn: ft.IconButton
    pdf_zoom_in_btn: ft.IconButton
    pdf_page_label: ft.Text
    pdf_zoom_label: ft.Text

    # ZÓNA 2b
    tracks_table: ft.DataTable
    json_text: ft.TextField
    json_copy_btn: ft.ElevatedButton
    json_save_btn: ft.ElevatedButton

    # Nastavení
    files_list: ft.ListView
    models_list: ft.Column
    pick_files_btn: ft.ElevatedButton
    clear_files_btn: ft.TextButton
    run_tests_btn: ft.ElevatedButton
    cancel_btn: ft.TextButton
    concurrency_slider: ft.Slider
    choose_out_dir_btn: ft.ElevatedButton

    def __init__(self) -> None:
        self.client = OpenRouterClient()
        self.pdf_processor = PDFProcessor()
        self.test_runner = TestRunner(self.client, self.pdf_processor, getattr(config, "get_prompt_template", lambda: "")())

        self.available_models = []
        defaults = getattr(config, "get_default_models", lambda: [])()
        persisted = getattr(config, "get_selected_models", lambda: None)()
        self.selected_models = set(persisted or defaults)

        self.pdf_files = []

        self.results_store = []
        self.album_rows = []
        self.filtered_album_rows = []
        self.selected_album = None
        self.selected_side = None

        self.pdf_page_cache = OrderedDict()
        self.pdf_cache_limit = 50
        self.viewer_current_file = None
        self.viewer_current_page = 0
        self.viewer_total_pages = 0
        self.pdf_zoom = 1.25

        self.save_dir = Path(getattr(config, "get_output_dir", lambda: Path.cwd() / "output")())
        self.save_same_dir_switch = ft.Switch(label="Ukládat do složky PDF", value=False)

        self.start_ts = 0.0
        self.completed = 0
        self.total = 0

    # -------------------- BOOT --------------------
    def main(self, page: ft.Page):
        self.page = page
        self.page.title = "Výtažek z vinyl cutting sheets"
        self.page.vertical_alignment = ft.MainAxisAlignment.START
        self.page.horizontal_alignment = ft.CrossAxisAlignment.STRETCH
        self.page.theme = ft.Theme(color_scheme_seed="blue")
        w, h = getattr(config, "get_window_size", lambda: (1200, 800))()
        self.page.window.width = w
        self.page.window.height = h

        self.page.on_keyboard_event = self._on_key

        self.build_ui()
        self.page.add(self.tabs)
        self.page.run_task(self.init_models)

    # -------------------- HELPERS --------------------
    def notify(self, text: str, *, ok: bool = True) -> None:
        self.page.open(ft.SnackBar(content=ft.Text(text),
                                   bgcolor=ft.Colors.GREEN_400 if ok else ft.Colors.RED_400,
                                   duration=2000))

    def _album_from_result(self, r: TestResult) -> Optional[Dict[str, Any]]:
        if r.json_result and isinstance(r.json_result, dict):
            return r.json_result
        try:
            if r.response:
                return json.loads(r.response)
        except Exception:
            return None
        return None

    def _eta_text(self) -> str:
        if self.completed == 0 or self.total == 0:
            return "ETA: —"
        elapsed = time.perf_counter() - self.start_ts
        avg = elapsed / max(1, self.completed)
        rem = max(0, self.total - self.completed)
        eta_s = int(avg * rem)
        m, s = divmod(eta_s, 60)
        return f"ETA: {m:02d}:{s:02d}"

    # -------------------- UI BUILD --------------------
    def build_ui(self) -> None:
        results_tab = self._build_results_layout()
        settings_tab = self._build_settings_layout()
        self.tabs = ft.Tabs(
            selected_index=0,
            tabs=[ft.Tab(text="Výsledky", content=results_tab),
                  ft.Tab(text="Nastavení a spuštění", content=settings_tab)],
            expand=True,
        )

    # ----- SETTINGS TAB -----
    def _build_settings_layout(self) -> ft.Control:
        file_picker = ft.FilePicker(on_result=self._on_pick_files)
        dir_picker = ft.FilePicker(on_result=self._on_pick_output_dir)
        self.page.overlay.append(file_picker)
        self.page.overlay.append(dir_picker)

        self.pick_files_btn = ft.ElevatedButton(
            "Vybrat PDF soubory",
            icon=ft.Icons.ATTACH_FILE,
            on_click=lambda _: file_picker.pick_files(allow_multiple=True, allowed_extensions=["pdf"]),
        )
        self.clear_files_btn = ft.TextButton("Vyčistit seznam", on_click=lambda _: self._clear_files())

        self.files_list = ft.ListView(spacing=6, expand=False, height=180)
        self.models_list = ft.Column(scroll=ft.ScrollMode.AUTO, height=260)

        default_conc = int(getattr(config, "get_concurrency", lambda: 3)())
        self.concurrency_slider = ft.Slider(min=1, max=16, divisions=15, value=default_conc, label="{value}",
                                            on_change=lambda e: getattr(config, "set_concurrency", lambda v: None)(int(e.control.value)))

        self.run_tests_btn = ft.ElevatedButton("Spustit zpracování", icon=ft.Icons.PLAY_ARROW,
                                               on_click=lambda _: self.page.run_task(self.run_tests), disabled=True)
        self.cancel_btn = ft.TextButton("Zrušit", icon=ft.Icons.CLOSE, on_click=lambda _: self._cancel_run(), disabled=True)
        self.progress_bar = ft.ProgressBar(value=0, visible=False)
        self.status_line = ft.Text("Připraveno")

        settings_btn = ft.ElevatedButton("Nastavení promptu", icon=ft.Icons.SETTINGS, on_click=self._open_prompt_settings)

        models_card = ft.Card(
            content=ft.Container(
                content=ft.Column(
                    [
                        ft.Row(
                            [
                                ft.Icon(ft.Icons.HUB_OUTLINED),
                                ft.Text("Modely (OpenRouter)", weight=ft.FontWeight.BOLD),
                                ft.Row([
                                    ft.ElevatedButton("Načíst modely", icon=ft.Icons.REFRESH,
                                                      on_click=lambda _: self.page.run_task(self.init_models)),
                                    ft.TextButton("Vybrat vše", on_click=lambda _: self._select_models(all_=True)),
                                    ft.TextButton("Zrušit výběr", on_click=lambda _: self._select_models(all_=False)),
                                ], spacing=8)
                            ],
                            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        ),
                        ft.Container(self.models_list, border=ft.border.all(1, ft.Colors.GREY_300),
                                     border_radius=8, padding=10),
                        ft.Row([ft.Text("Současně běžících úloh:"), self.concurrency_slider],
                               alignment=ft.MainAxisAlignment.START),
                    ],
                    spacing=12,
                ),
                padding=16,
                border_radius=12,
            )
        )

        self.choose_out_dir_btn = ft.ElevatedButton(
            f"Změnit cílovou složku ({self.save_dir})", icon=ft.Icons.FOLDER_OPEN,
            on_click=lambda _: dir_picker.get_directory_path(dialog_title="Vyber cílovou složku"),
        )

        return ft.Container(
            ft.Column(
                [
                    ft.Text("Vstupy a konfigurace", weight=ft.FontWeight.BOLD, size=18),
                    ft.Row([self.pick_files_btn, self.clear_files_btn, settings_btn], spacing=10),
                    ft.Text("Vybrané soubory:", weight=ft.FontWeight.BOLD),
                    ft.Container(self.files_list, border=ft.border.all(1, ft.Colors.GREY_300),
                                 border_radius=8, padding=10),
                    models_card,
                    ft.Row([self.run_tests_btn, self.cancel_btn], spacing=10),
                    self.progress_bar,
                    self.status_line,
                    ft.Row([self.save_same_dir_switch, self.choose_out_dir_btn],
                           alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                ],
                spacing=15,
                expand=True,
            ),
            padding=10,
            expand=True,
        )

    # ----- RESULTS TAB -----
    def _build_results_layout(self) -> ft.Control:
        self.search_field_album = ft.TextField(label="Hledat (soubor/JSON)", on_submit=lambda _: self._apply_album_filters())
        self.status_filter_album = ft.Dropdown(
            label="Stav", value="ALL", width=140,
            options=[ft.dropdown.Option("ALL"), ft.dropdown.Option("OK"), ft.dropdown.Option("ERROR")],
            on_change=lambda _: self._apply_album_filters(),
        )
        self.model_filter_album = ft.Dropdown(
            label="Model", value="ALL", width=180, options=[ft.dropdown.Option("ALL")],
            on_change=lambda _: self._apply_album_filters(),
        )
        self.sort_field_dd = ft.Dropdown(
            label="Seřadit podle", value="Soubor", width=160,
            options=[ft.dropdown.Option(x) for x in ["Soubor", "Model", "Stav", "Stran", "Tracks"]],
            on_change=lambda _: self._apply_album_filters(),
        )
        self.sort_dir_dd = ft.Dropdown(
            label="Směr", value="Vzestupně", width=140,
            options=[ft.dropdown.Option("Vzestupně"), ft.dropdown.Option("Sestupně")],
            on_change=lambda _: self._apply_album_filters(),
        )
        self.save_all_btn = ft.ElevatedButton("Uložit vše", icon=ft.Icons.SAVE_ALT, on_click=self._save_all_json)

        self.albums_table = ft.DataTable(
            columns=[
                ft.DataColumn(ft.Text("PDF soubor")),
                ft.DataColumn(ft.Text("Model")),
                ft.DataColumn(ft.Text("Stav")),
                ft.DataColumn(ft.Text("Stran")),
                ft.DataColumn(ft.Text("Tracks")),
                ft.DataColumn(ft.Text("Info")),
            ],
            rows=[],
        )

        left_zone = ft.Column(
            [
                ft.Row([self.search_field_album, self.status_filter_album, self.model_filter_album,
                        self.sort_field_dd, self.sort_dir_dd, self.save_all_btn], spacing=8),
                ft.Container(self.albums_table, expand=True, border=ft.border.all(1, ft.Colors.GREY_300),
                             border_radius=8, padding=8),
            ],
            expand=True,
        )

        # Přehled stran
        self.sides_table = ft.DataTable(
            columns=[ft.DataColumn(ft.Text("Strana")), ft.DataColumn(ft.Text("Délka")), ft.DataColumn(ft.Text("Tracks"))],
            rows=[],
        )
        sides_tab = ft.Container(self.sides_table, height=260, border=ft.border.all(1, ft.Colors.GREY_300),
                                 border_radius=8, padding=8)

        # PDF viewer
        self.pdf_prev_btn = ft.IconButton(icon=ft.Icons.ARROW_BACK, on_click=lambda _: self._pdf_prev_page())
        self.pdf_next_btn = ft.IconButton(icon=ft.Icons.ARROW_FORWARD, on_click=lambda _: self._pdf_next_page())
        self.pdf_zoom_out_btn = ft.IconButton(icon=ft.Icons.ZOOM_OUT, on_click=lambda _: self._pdf_zoom(-0.25))
        self.pdf_zoom_in_btn = ft.IconButton(icon=ft.Icons.ZOOM_IN, on_click=lambda _: self._pdf_zoom(+0.25))
        self.pdf_page_label = ft.Text("–/–")
        self.pdf_zoom_label = ft.Text("Zoom: 125%")
        self.pdf_img = ft.Image(src=None, expand=True, fit=ft.ImageFit.CONTAIN)

        pdf_toolbar = ft.Row(
            [self.pdf_prev_btn, self.pdf_next_btn, ft.Text("Stránka:"), self.pdf_page_label, ft.Container(expand=True),
             self.pdf_zoom_out_btn, self.pdf_zoom_in_btn, self.pdf_zoom_label],
            alignment=ft.MainAxisAlignment.START,
        )

        pdf_body: ft.Control = (self.pdf_img if _HAVE_PYMUPDF else
                                ft.Text("PDF náhled není dostupný (chybí PyMuPDF). pip install pymupdf",
                                        color=ft.Colors.AMBER_700))

        pdf_tab = ft.Container(ft.Column([pdf_toolbar, pdf_body], spacing=8), height=260,
                               border=ft.border.all(1, ft.Colors.GREY_300), border_radius=8, padding=8)

        top_right_tabs = ft.Tabs(selected_index=0,
                                 tabs=[ft.Tab(text="Přehled stran", content=sides_tab),
                                       ft.Tab(text="PDF Viewer", content=pdf_tab)],
                                 expand=False)

        # Detail strany
        self.tracks_table = ft.DataTable(
            columns=[
                ft.DataColumn(ft.Text("Position")),
                ft.DataColumn(ft.Text("Title")),
                ft.DataColumn(ft.Text("Duration (sec)")),
                ft.DataColumn(ft.Text("Duration (mm:ss)")),
            ],
            rows=[],
        )
        self.json_text = ft.TextField(multiline=True, min_lines=12, max_lines=22, read_only=True, expand=True)
        self.json_copy_btn = ft.ElevatedButton("Kopírovat JSON", icon=ft.Icons.CONTENT_COPY,
                                               on_click=lambda _: self._copy_json())
        self.json_save_btn = ft.ElevatedButton("Uložit tento JSON", icon=ft.Icons.SAVE,
                                               on_click=lambda _: self._save_current_json())
        json_toolbar = ft.Row([self.json_copy_btn, self.json_save_btn], alignment=ft.MainAxisAlignment.START)

        bottom_right_tabs = ft.Tabs(
            selected_index=0,
            tabs=[
                ft.Tab(text="Skladby", content=ft.Container(self.tracks_table, padding=8, expand=True)),
                ft.Tab(text="JSON",
                       content=ft.Container(ft.Column([json_toolbar, self.json_text], spacing=8),
                                            padding=8, expand=True)),
            ],
            expand=True,
        )

        right_zone = ft.Column(
            [top_right_tabs,
             ft.Container(bottom_right_tabs, expand=True, border=ft.border.all(1, ft.Colors.GREY_300), border_radius=8)],
            expand=True,
        )

        content = ft.Row([ft.Container(left_zone, width=560), ft.VerticalDivider(), ft.Container(right_zone, expand=True)],
                         expand=True)
        return ft.Container(content, padding=10, expand=True)

    # -------------------- MODELS & FILES --------------------
    async def init_models(self) -> None:
        try:
            self.available_models = await self.client.list_models_async()
            self.available_models.sort()
        except Exception as e:
            self.notify(f"Načtení modelů selhalo: {e}", ok=False)
            return

        if self.models_list.controls is not None:
            self.models_list.controls.clear()

        self.model_filter_album.options = [ft.dropdown.Option("ALL")] + [ft.dropdown.Option(m) for m in self.available_models]
        self.model_filter_album.value = "ALL"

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

    def _select_models(self, *, all_: bool) -> None:
        self.selected_models = set(self.available_models) if all_ else set()
        for c in list(self.models_list.controls or []):
            if isinstance(c, ft.Checkbox):
                c.value = all_
        if hasattr(config, "set_selected_models"):
            getattr(config, "set_selected_models")(list(self.selected_models))
        self._update_run_button_state()
        self.page.update()

    def _update_run_button_state(self) -> None:
        self.run_tests_btn.disabled = not self.pdf_files or not self.selected_models

    def _remove_file_at_index(self, idx: int) -> None:
        if 0 <= idx < len(self.pdf_files):
            del self.pdf_files[idx]
            self._render_files_list()

    def _clear_files(self) -> None:
        self.pdf_files = []
        self._render_files_list()

    def _render_files_list(self) -> None:
        if self.files_list.controls is not None:
            self.files_list.controls.clear()
        for i, p in enumerate(self.pdf_files):
            row = ft.Row([
                ft.Text(p.name),
                ft.Container(expand=True),
                ft.IconButton(icon=ft.Icons.CLOSE, tooltip="Odebrat",
                              on_click=lambda _e, ii=i: self._remove_file_at_index(ii))
            ], alignment=ft.MainAxisAlignment.START)
            self.files_list.controls.append(row)
        self._update_run_button_state()
        self.page.update()

    def _on_pick_files(self, e: ft.FilePickerResultEvent):
        if not e.files:
            return
        async def _load():
            new_paths = [Path(f.path) for f in e.files]
            self.pdf_files.extend(new_paths)
            self._render_files_list()
        self.page.run_task(_load)

    def _on_pick_output_dir(self, e: ft.FilePickerResultEvent):
        if not e.path:
            return
        self.save_dir = Path(e.path)
        if hasattr(config, "set_output_dir"):
            getattr(config, "set_output_dir")(self.save_dir.as_posix())
        self.choose_out_dir_btn.text = f"Změnit cílovou složku ({self.save_dir})"
        self.page.update()

    def _on_checkbox_changed(self, e: ft.ControlEvent):
        model_name = str(e.control.data)
        if bool(e.control.value):
            self.selected_models.add(model_name)
        else:
            self.selected_models.discard(model_name)
        if hasattr(config, "set_selected_models"):
            getattr(config, "set_selected_models")(list(self.selected_models))
        self._update_run_button_state()
        self.page.update()

    # -------------------- RESULTS AGGREGATION --------------------
    def _rebuild_album_rows(self) -> None:
        rows: List[AlbumRow] = []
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
            all_sides = ["A", "B", "C", "D", "E", "F", "G", "H"]
            present = [s for s in all_sides if any(t.get("side") == s for t in tracks) or side_lengths.get(s)]
            rows.append(AlbumRow(
                id=rid, file_name=file_name, model=model, ok=ok,
                sides_count=len(present), tracks_total=len(tracks),
                result_index=idx, album=album, error=r.error,
            ))
            rid += 1
        self.album_rows = rows
        self._apply_album_filters(recompute=False)

    def _apply_album_filters(self, recompute: bool = False) -> None:
        if recompute:
            self._rebuild_album_rows()

        q = (self.search_field_album.value or "").strip().lower() if hasattr(self, "search_field_album") else ""
        status = self.status_filter_album.value if hasattr(self, "status_filter_album") else "ALL"
        model_filter = self.model_filter_album.value if hasattr(self, "model_filter_album") else "ALL"

        filtered: List[AlbumRow] = []
        for ar in self.album_rows:
            hay = ar.file_name.lower()
            if q:
                hay += " " + json.dumps(ar.album, ensure_ascii=False).lower()
            if q and q not in hay:
                continue
            if status == "OK" and not ar.ok:
                continue
            if status == "ERROR" and ar.ok:
                continue
            if model_filter != "ALL" and ar.model != model_filter:
                continue
            filtered.append(ar)

        sort_field = self.sort_field_dd.value if hasattr(self, "sort_field_dd") else "Soubor"
        desc = (self.sort_dir_dd.value == "Sestupně") if hasattr(self, "sort_dir_dd") else False

        def sort_key(a: AlbumRow):
            if sort_field == "Model":
                return a.model.lower()
            if sort_field == "Stav":
                return 0 if a.ok else 1
            if sort_field == "Stran":
                return a.sides_count
            if sort_field == "Tracks":
                return a.tracks_total
            # default: Soubor
            return a.file_name.lower()

        filtered.sort(key=sort_key, reverse=desc)
        self.filtered_album_rows = filtered
        self._refresh_albums_table()

    # -------------------- TABLE RENDERING --------------------
    def _refresh_albums_table(self) -> None:
        _rows(self.albums_table).clear()

        def make_on_select(idx: int, arow: AlbumRow):
            def _on_select_changed(_e: ft.ControlEvent):
                for r in _rows(self.albums_table):
                    r.selected = False
                rl = _rows(self.albums_table)
                if 0 <= idx < len(rl):
                    rl[idx].selected = True
                self._set_selected_album(arow)
                self.page.update()
            return _on_select_changed

        for i, arow in enumerate(self.filtered_album_rows):
            status_text = "OK" if arow.ok else "ERROR"
            status_color = ft.Colors.GREEN if arow.ok else ft.Colors.RED
            info_cell = ft.Row([
                ft.Icon(name=ft.Icons.ERROR_OUTLINE if not arow.ok else ft.Icons.CHECK_CIRCLE_OUTLINE,
                        color=ft.Colors.RED if not arow.ok else ft.Colors.GREEN,
                        tooltip=(arow.error or "Vše v pořádku"))
            ])

            _rows(self.albums_table).append(
                ft.DataRow(
                    selected=False,
                    on_select_changed=make_on_select(i, arow),
                    cells=[
                        ft.DataCell(ft.Text(arow.file_name)),
                        ft.DataCell(ft.Text(arow.model)),
                        ft.DataCell(ft.Text(status_text, color=status_color)),
                        ft.DataCell(ft.Text(str(arow.sides_count))),
                        ft.DataCell(ft.Text(str(arow.tracks_total))),
                        ft.DataCell(info_cell),
                    ],
                )
            )

        rl = _rows(self.albums_table)
        if rl:
            rl[0].selected = True
            self._set_selected_album(self.filtered_album_rows[0])

        self.page.update()

    def _set_selected_album(self, arow: AlbumRow) -> None:
        self.selected_album = arow
        self.selected_side = None
        self._render_sides_for_album(arow)
        self._render_pdf_for_album(arow)
        first_side = self._first_present_side(arow.album)
        if first_side:
            self._render_tracks_for_side(arow, first_side)

    def _first_present_side(self, album: Dict[str, Any]) -> Optional[str]:
        tracks: List[Dict[str, Any]] = list(album.get("tracks", []))
        side_lengths: Dict[str, Optional[str]] = dict(album.get("side_lengths", {}))
        for s in ["A", "B", "C", "D", "E", "F", "G", "H"]:
            if any(t.get("side") == s for t in tracks) or side_lengths.get(s):
                return s
        return None

    def _render_sides_for_album(self, arow: AlbumRow) -> None:
        album = arow.album
        tracks: List[Dict[str, Any]] = list(album.get("tracks", []))
        side_lengths: Dict[str, Optional[str]] = dict(album.get("side_lengths", {}))

        data: List[SideRow] = []
        for s in ["A", "B", "C", "D", "E", "F", "G", "H"]:
            side_tracks = [t for t in tracks if t.get("side") == s]
            if not side_tracks and not side_lengths.get(s):
                continue
            cnt = len(side_tracks)
            dur_str = side_lengths.get(s) or ""
            if not dur_str:
                sec_sum = sum(int(t.get("length_seconds") or 0) for t in side_tracks)
                dur_str = _mmss(sec_sum)
            data.append(SideRow(side=s, duration=dur_str, tracks_count=cnt))

        _rows(self.sides_table).clear()

        def make_on_select(row_idx: int, side: str):
            def _on_select_changed(_e: ft.ControlEvent):
                for i, r in enumerate(_rows(self.sides_table)):
                    r.selected = (i == row_idx)
                self._render_tracks_for_side(arow, side)
                self.page.update()
            return _on_select_changed

        for i, sr in enumerate(data):
            _rows(self.sides_table).append(
                ft.DataRow(
                    selected=(sr.side == self.selected_side),
                    on_select_changed=make_on_select(i, sr.side),
                    cells=[ft.DataCell(ft.Text(sr.side)),
                           ft.DataCell(ft.Text(sr.duration)),
                           ft.DataCell(ft.Text(str(sr.tracks_count)))],
                )
            )
        self.page.update()

    # --- PDF Viewer + LRU cache + Zoom ---
    def _render_pdf_for_album(self, arow: AlbumRow) -> None:
        if not _HAVE_PYMUPDF:
            self.pdf_page_label.value = "–/–"
            self.pdf_img.src = None
            self.page.update()
            return
        new_file = Path(self.results_store[arow.result_index].file_path)
        if self.viewer_current_file is None or self.viewer_current_file != new_file:
            self.pdf_page_cache.clear()
        self.viewer_current_file = new_file
        self.viewer_current_page = 0
        try:
            with fitz.open(self.viewer_current_file.as_posix()) as doc:  # type: ignore
                self.viewer_total_pages = int(doc.page_count)
        except Exception:
            self.viewer_total_pages = 0
        self._update_pdf_image()

    def _lru_put(self, key: Tuple[str, int, float], data_url: str) -> None:
        self.pdf_page_cache[key] = data_url
        self.pdf_page_cache.move_to_end(key)
        while len(self.pdf_page_cache) > self.pdf_cache_limit:
            self.pdf_page_cache.popitem(last=False)

    def _get_pdf_page_image_base64(self, file_path: Path, page_index: int, zoom: float) -> Optional[str]:
        key = (file_path.as_posix(), page_index, round(zoom, 2))
        if key in self.pdf_page_cache:
            self.pdf_page_cache.move_to_end(key)
            return self.pdf_page_cache[key]
        if not _HAVE_PYMUPDF:
            return None
        try:
            with fitz.open(file_path.as_posix()) as doc:  # type: ignore
                page = doc.load_page(page_index)
                mat = fitz.Matrix(zoom, zoom)  # type: ignore
                pix = page.get_pixmap(matrix=mat)  # type: ignore
                img_bytes = pix.tobytes("png")  # type: ignore
                b64 = base64.b64encode(img_bytes).decode("ascii")
                data_url = f"data:image/png;base64,{b64}"
                self._lru_put(key, data_url)
                return data_url
        except Exception:
            return None

    def _update_pdf_image(self) -> None:
        if not _HAVE_PYMUPDF or self.viewer_current_file is None or self.viewer_total_pages <= 0:
            self.pdf_page_label.value = "–/–"
            self.pdf_img.src = None
            self.page.update()
            return
        idx = max(0, min(self.viewer_current_page, self.viewer_total_pages - 1))
        self.viewer_current_page = idx
        self.pdf_page_label.value = f"{idx + 1}/{self.viewer_total_pages}"
        self.pdf_zoom_label.value = f"Zoom: {int(self.pdf_zoom * 100)}%"
        img_src = self._get_pdf_page_image_base64(self.viewer_current_file, idx, self.pdf_zoom)
        self.pdf_img.src = img_src
        self.page.update()

    def _pdf_prev_page(self) -> None:
        if not _HAVE_PYMUPDF or self.viewer_total_pages <= 0:
            return
        self.viewer_current_page = max(0, self.viewer_current_page - 1)
        self._update_pdf_image()

    def _pdf_next_page(self) -> None:
        if not _HAVE_PYMUPDF or self.viewer_total_pages <= 0:
            return
        self.viewer_current_page = min(self.viewer_total_pages - 1, self.viewer_current_page + 1)
        self._update_pdf_image()

    def _pdf_zoom(self, delta: float) -> None:
        self.pdf_zoom = max(0.5, min(3.0, self.pdf_zoom + delta))
        self._update_pdf_image()

    # --- ZÓNA 2b ---
    def _render_tracks_for_side(self, arow: AlbumRow, side: str) -> None:
        self.selected_side = side
        album = arow.album
        tracks: List[Dict[str, Any]] = list(album.get("tracks", []))
        side_tracks = [t for t in tracks if t.get("side") == side]
        side_tracks.sort(key=lambda x: int(x.get("position") or 0))

        _rows(self.tracks_table).clear()
        for t in side_tracks:
            sec = int(t.get("length_seconds") or 0)
            _rows(self.tracks_table).append(
                ft.DataRow(
                    cells=[
                        ft.DataCell(ft.Text(str(t.get("position") or ""))),
                        ft.DataCell(ft.Text(str(t.get("title") or ""))),
                        ft.DataCell(ft.Text(str(sec))),
                        ft.DataCell(ft.Text(_mmss(sec))),
                    ]
                )
            )

        self.json_text.value = json.dumps(album, ensure_ascii=False, indent=2)
        self.page.update()

    # -------------------- SAVE --------------------
    def _target_save_dir_for(self, result: TestResult) -> Path:
        if self.save_same_dir_switch.value:
            return Path(result.file_path).parent
        assert self.save_dir is not None
        return self.save_dir

    def _save_all_json(self, _e=None):
        if not self.results_store:
            self.notify("Nemám co uložit.", ok=False)
            return
        saved = 0
        for r in self.results_store:
            album = self._album_from_result(r)
            if not album:
                continue
            out_dir = self._target_save_dir_for(r)
            out_dir.mkdir(parents=True, exist_ok=True)
            safe_model = r.model.replace("/", "_")
            out_path = out_dir / f"{Path(r.file_path).stem}.{safe_model}.json"
            out_path.write_text(json.dumps(album, ensure_ascii=False, indent=2), encoding="utf-8")
            saved += 1
        self.notify(f"Uloženo {saved} JSON souborů.", ok=True)

    def _save_current_json(self):
        if not self.selected_album:
            self.notify("Není vybrán žádný výsledek.", ok=False)
            return
        r = self.results_store[self.selected_album.result_index]
        album = self._album_from_result(r)
        if not album:
            self.notify("Tento výsledek nemá JSON.", ok=False)
            return
        out_dir = self._target_save_dir_for(r)
        out_dir.mkdir(parents=True, exist_ok=True)
        safe_model = r.model.replace("/", "_")
        out_path = out_dir / f"{Path(r.file_path).stem}.{safe_model}.json"
        out_path.write_text(json.dumps(album, ensure_ascii=False, indent=2), encoding="utf-8")
        self.notify(f"Uloženo: {out_path.name}", ok=True)

    def _copy_json(self):
        if not self.json_text.value:
            return
        try:
            self.page.set_clipboard(self.json_text.value)
            self.notify("JSON zkopírován do schránky.", ok=True)
        except Exception:
            self.notify("Kopírování do schránky selhalo.", ok=False)

    # -------------------- PROMPT SETTINGS --------------------
    def _open_prompt_settings(self, _e):
        get_prompt = getattr(config, "get_prompt_template", lambda: "")
        set_prompt = getattr(config, "set_prompt_template", lambda v: None)
        current_prompt = get_prompt()
        prompt_field = ft.TextField(label="Prompt šablona", value=current_prompt,
                                   multiline=True, min_lines=5, max_lines=16, expand=True,
                                   helper_text="Použij {pdf_text} a {source_path}")

        def save_prompt(_):
            new_prompt = (prompt_field.value or "").strip()
            if not new_prompt:
                self.notify("Prompt nemůže být prázdný!", ok=False); return
            if "{pdf_text}" not in new_prompt:
                self.notify("Prompt musí obsahovat {pdf_text}!", ok=False); return
            set_prompt(new_prompt)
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

    # -------------------- HOTKEYS --------------------
    def _on_key(self, e: ft.KeyboardEvent):
        if e.key == "Arrow Left":
            self._pdf_prev_page()
        elif e.key == "Arrow Right":
            self._pdf_next_page()
        elif e.key.lower() == "s" and (e.ctrl or e.meta):
            self._save_current_json()
        elif e.key == "Enter":
            self._apply_album_filters()

    # -------------------- RUN / CANCEL --------------------
    async def run_tests(self):
        if not self.pdf_files or not self.selected_models:
            self.notify("Nejprve vyber soubory a modely.", ok=False)
            return

        self.tabs.selected_index = 0

        self.results_store.clear(); self.album_rows.clear(); self.filtered_album_rows.clear()
        self.selected_album = None; self.selected_side = None
        _rows(self.albums_table).clear(); _rows(self.sides_table).clear(); _rows(self.tracks_table).clear()
        self.json_text.value = ""
        self.viewer_current_file = None; self.viewer_current_page = 0; self.viewer_total_pages = 0
        self.pdf_page_cache.clear(); self._update_pdf_image()

        self.progress_bar.visible = True; self.progress_bar.value = 0
        self.run_tests_btn.disabled = True; self.cancel_btn.disabled = False
        self.status_line.value = "Zpracovávám…"
        self.page.update()

        self.start_ts = time.perf_counter()
        self.completed = 0
        self.total = len(self.pdf_files) * len(self.selected_models)

        conc = int(self.concurrency_slider.value)
        if hasattr(config, "set_concurrency"):
            getattr(config, "set_concurrency")(conc)

        async def on_result_callback(result: TestResult):
            self.results_store.append(result)
            self._rebuild_album_rows()
            self.completed += 1
            self.progress_bar.value = self.completed / max(1, self.total)
            self.status_line.value = f"Hotovo {self.completed}/{self.total} • {self._eta_text()}"
            self.page.update()

        await self.test_runner.run_tests_on_files(
            self.pdf_files, list(self.selected_models), on_result_callback, concurrency=conc
        )

        self.progress_bar.visible = False
        self.run_tests_btn.disabled = False
        self.cancel_btn.disabled = True

        ok_cnt = sum(1 for r in self.results_store if r.success)
        err_cnt = sum(1 for r in self.results_store if not r.success)
        self.status_line.value = f"Dokončeno. OK: {ok_cnt}, ERR: {err_cnt}"
        self.page.update()
        self.notify("Zpracování dokončeno!", ok=True)

    def _cancel_run(self):
        cancel_fn = getattr(self.test_runner, "request_cancel", None)
        if callable(cancel_fn):
            cancel_fn()
            self.cancel_btn.disabled = True
            self.status_line.value = "Ruším… (probíhající požadavky doběhnou)"
        else:
            self.status_line.value = "Tuhle verzi běhu nelze zrušit (aktualizuj TestRunner)."
        self.page.update()


if __name__ == "__main__":
    ft.app(target=GuiApp().main)
