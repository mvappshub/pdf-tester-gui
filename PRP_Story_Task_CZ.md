---
name: "Story PRP – PDF Content Tester (Flet)"
description: "Konverze záměru do vykonatelných implementačních úkolů"
---

## Původní příběh (Original Story)

```
Jako uživatel chci porovnat, jak různé LLM (přes OpenRouter) shrnují obsah mých PDF souborů,
abych mohl rychle posoudit kvalitu, rychlost a cenu odpovědí jednotlivých modelů.
```

## Metadata příběhu (Story Metadata)

**Typ**: Feature
**Odhadovaná složitost**: Medium
**Hlavní dotčené systémy**: GUI (Flet), PDF zpracování (PyPDF2), OpenRouter integrace (httpx), orchestrace testů (asyncio)

---

## Kontextové reference (CONTEXT REFERENCES)

- gui_app.py – Hlavní Flet GUI; workflow výběru souborů, modelů a zobrazení výsledků
- src/openrouter_client.py – OpenRouter API klient (list_models, chat/completions)
- src/pdf_processor.py – Získání metadat PDF a extrakce textu
- src/test_runner.py – Asynchronní orchestrátor testů; dataclass TestResult
- requirements.txt – seznam závislostí (flet, httpx, python-dotenv, pandas, PyPDF2, Pillow)

---

## IMPLEMENTAČNÍ ÚKOLY (IMPLEMENTATION TASKS)

[Úkoly v pořadí závislostí; každý blok je atomický a ověřitelný]

### CREATE tests/test_pdf_processor.py:

- IMPLEMENT: Unit testy pro get_pdf_info (existující/neexistující soubor) a extract_text (max_pages, poškozené PDF)
- PATTERN: PyPDF2.PdfReader – práce s chybami; očekávaný návrat PDFInfo
- IMPORTS: from src.pdf_processor import PDFProcessor, PDFInfo; from pathlib import Path
- GOTCHA: Poškozená PDF mohou vyhazovat výjimky; extrakce může vracet prázdný řetězec
- VALIDATE: `pytest tests/test_pdf_processor.py -q`

### CREATE tests/test_test_runner.py:

- IMPLEMENT: Testy _run_single_test pro success path (mock OpenRouterClient.get_completion) a error path (mock PDFProcessor.extract_text nebo API error)
- PATTERN: asyncio testy s pytest.mark.asyncio; dataclass TestResult
- IMPORTS: from src.test_runner import TestRunner, TestResult; from src.openrouter_client import OpenRouterClient; from src.pdf_processor import PDFProcessor
- GOTCHA: Pečlivé nastavení awaitable callbacku v testu; omezení paralelismu dle potřeby
- VALIDATE: `pytest tests/test_test_runner.py -q`

### UPDATE src/openrouter_client.py:

- ADD: Jemnější kategorizace chyb (timeout vs. HTTPStatusError vs. ostatní) a jednotné logování
- PATTERN: httpx.AsyncClient s explicitními timeouty; návrat slovníku se shodnou strukturou
- IMPORTS: import logging; logging.getLogger(__name__)
- GOTCHA: Neměnit veřejný kontrakt get_completion (success, content, tokens_used, response_time, error)
- VALIDATE: `python -c "import asyncio; from src.openrouter_client import OpenRouterClient; print('✓ import ok')"`

### UPDATE gui_app.py (volitelné):

- ADD: Export výsledků do CSV (pandas) – tlačítko „Exportovat výsledky“ vedle „Spustit testy“
- PATTERN: Nasbírat rows z DataTable → převod na pandas.DataFrame → df.to_csv("results.csv", index=False)
- IMPORTS: import pandas as pd
- GOTCHA: DataTable může mít dlouhé texty – vhodně omezit na ukázku/ELLIPSIS a ukládat plnou odpověď do CSV
- VALIDATE: `python gui_app.py` a ruční ověření

### CREATE src/__init__.py (volitelné):

- ADD: Prázdný soubor pro explicitní Python package
- VALIDATE: `python -c "import src; print('✓')"`

---

## Validační smyčka (Validation Loop)

### Level 1: Syntax & Style

```bash
ruff check src/ --fix || true
mypy src/ || true
ruff format src/
```

### Level 2: Unit testy

```bash
pytest -q
pytest tests/test_pdf_processor.py -q
pytest tests/test_test_runner.py -q
```

### Level 3: Integrační testy (manuální)

```bash
python gui_app.py
# Ověřte načtení modelů, výběr PDF, průběh testů a zobrazení výsledků v tabulce
```

### Level 4: Doménové / kreativní

```bash
# Vyšší počet kombinací n souborů × m modelů a sledování limitů OpenRouter
# Ověření kvality shrnutí na reálných dokumentech
```

---

## COMPLETION CHECKLIST

- [ ] Všechny výše definované úkoly dokončeny
- [ ] Každý úkol má úspěšně prošlou validaci
- [ ] Testy procházejí, žádné linting chyby ani typové chyby (pokud nástroje použity)
- [ ] Akceptační kritéria příběhu splněna

---

## Poznámky

- Pro běh přes OpenRouter je nutný OPENROUTER_API_KEY v prostředí (doporučeno použít .env + python-dotenv)
- Při vysoké paralelizaci dbejte na rate limiting; případně přidejte semafor/omezení souběžnosti

