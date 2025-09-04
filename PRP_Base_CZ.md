name: "PRP – PDF Content Tester (Flet) – Implementační plán"
description: |
  Dokument vychází ze šablony „Base PRP Template v3 – Implementation-Focused with Precision Standards“
  a popisuje stávající projekt a navrhované kroky pro jeho zpevnění a další rozvoj.

---

## Cíl (Goal)

**Cíl funkce**: Desktopová/GUI aplikace pro hromadné testování sumarizačních schopností LLM nad PDF soubory, s možností výběru modelů (OpenRouter), paralelního běhu testů a zobrazení výsledků (odpověď, počet tokenů, čas).

**Dodávaný artefakt**: Funkční Flet GUI aplikace s těmito klíčovými částmi:
- Výběr PDF souborů
- Načtení a výběr modelů z OpenRouter
- Spuštění testů nad kombinací soubor × model (async)
- Tabulka výsledků s odpovědí, tokeny a časem

**Definice úspěchu**:
- Stabilní načtení modelů a provedení testů bez pádu aplikace
- Korektní práce s chybovými stavy (chybějící API klíč, nevalidní PDF, timeouty)
- Přehledná UI interakce, průběhový indikátor, zobrazení všech výsledků

## Uživatelská persona

**Cílový uživatel**: Vývojář / QA / AI výzkumník, který porovnává kvalitu a chování různých LLM při sumarizaci PDF.

**Use Case**: Uživatel vybere několik PDF, zvolí jeden či více modelů a nechá vygenerovat krátké shrnutí obsahu. Výsledky porovná podle kvality, času a spotřeby tokenů.

**User Journey**:
1) Spuštění aplikace; 2) Načtení modelů; 3) Výběr PDF; 4) Spuštění testů; 5) Průběžné vyhodnocování; 6) Kontrola tabulky výsledků.

**Pain Points Addressed**:
- Snadné porovnání více modelů najednou
- Minimalizace manuální práce (asynchronní běh, automatická tabulka)
- Základní metriky (tokens_used, response_time) hned po ruce

## Proč (Why)

- Urychlení a zpřesnění porovnání modelů nad reálnými PDF daty
- Přímá integrace s OpenRouter usnadňuje přepínání modelů
- Jednoduché GUI dostupné ne-technickým uživatelům

## Co (What)

- GUI ve Flet: výběr souborů, výpis modelů, spouštěcí tlačítko, progres, tabulka
- PDF zpracování: počet stran, velikost, extrakce textu prvních n stran
- OpenRouter klient: listování modelů a chat completions
- Test runner: asynchronní orchestrátor testů přes všechny kombinace (soubor × model)

### Kritéria úspěchu
- [ ] Spolehlivé načtení seznamu modelů (OpenRouter /models)
- [ ] Spuštění testů nad >1 PDF a >1 model současně
- [ ] Zobrazení všech výsledků v tabulce (odpověď, tokeny, čas)
- [ ] Ošetření chyb (timeout, chybějící API klíč, nevalidní PDF)

## Kompletní kontext

### Dokumentace & reference (MUST READ)
```yaml
- file: gui_app.py
  why: Hlavní GUI logika (Flet) – layout, výběr souborů, workflow, tabulka výsledků
  pattern: page.run_task pro async, Checkbox list pro výběr modelů
  gotcha: Aktualizace UI ve správných místech, povolení tlačítek dle stavu

- file: src/openrouter_client.py
  why: HTTP integrace s OpenRouter (list_models, chat/completions)
  pattern: httpx.AsyncClient s timeouts, error handling
  gotcha: Nutný OPENROUTER_API_KEY v prostředí; API limity a stavové chyby

- file: src/pdf_processor.py
  why: Získání informací o PDF a extrakce textu
  pattern: PyPDF2.PdfReader, bezpečné čtení prvních N stran
  gotcha: Extrakce může vracet prázdno; nekorektní PDF; výkon na velkých souborech

- file: src/test_runner.py
  why: Asynchronní běh testů přes kombinace (soubor × model)
  pattern: asyncio.gather, dataclass TestResult
  gotcha: Správné hlášení chyb do callbacku, škálování počtu úloh

- file: requirements.txt
  why: Knihovny: flet, httpx, python-dotenv, pandas, PyPDF2, Pillow
  gotcha: Volitelné nástroje jako ruff/mypy/pytest nejsou v requirements
```

### Aktuální strom kódu
```bash
.
├─ gui_app.py
├─ prp_base.md
├─ prp_story_task.md
├─ requirements.txt
└─ src/
   ├─ openrouter_client.py
   ├─ pdf_processor.py
   └─ test_runner.py
```

### Požadovaný strom kódu (doporučení)
```bash
.
├─ PRP_Base_CZ.md           # tento dokument
├─ PRP_Story_Task_CZ.md     # story/task dokument
├─ gui_app.py
├─ requirements.txt
├─ tests/
│  ├─ test_pdf_processor.py # unit testy PyPDF2 wrapperu
│  └─ test_test_runner.py   # unit testy orchestrace a chybových stavů
└─ src/
   ├─ __init__.py
   ├─ openrouter_client.py
   ├─ pdf_processor.py
   └─ test_runner.py
```

### Známé záludnosti & knihovní zvláštnosti
```python
# CRITICAL: OpenRouter vyžaduje platný OPENROUTER_API_KEY v prostředí (.env / systém)
# httpx: nastavte rozumné timeouty; HTTPStatusError zachytávat a logovat
# PyPDF2: extrakce textu nemusí vždy vrátit obsah; poškozené/scanované PDF
# Flet: asynchronní akce spouštět přes page.run_task; UI update po změně stavu
# Concurrency: vysoký počet kombinací (soubor × model) může trafit rate-limit
```

## Implementační blueprint

### Datové modely a struktury
- PDFInfo(dataclass): pages, size_mb (src/pdf_processor.py)
- TestResult(dataclass): file_path, model, success, response, tokens_used, response_time, error (src/test_runner.py)

Doporučení:
- Přidat jednoduché „settings“ čtené z env (.env, python-dotenv)
- Centralizovaný logger (úroveň INFO, varování pro chyby API a PDF)

### Implementační úkoly (podle závislostí)
```yaml
Task 1: VYTVOŘ tests/test_pdf_processor.py
  - IMPLEMENT: testy pro get_pdf_info a extract_text (validní/poškozené PDF, max_pages)
  - MOCK: simulovat poškozené PDF; kontrola návratové hodnoty PDFInfo

Task 2: VYTVOŘ tests/test_test_runner.py
  - IMPLEMENT: testy _run_single_test pro success i error path (mock OpenRouterClient, PDFProcessor)
  - PATTERN: asyncio testy (pytest.mark.asyncio)

Task 3: UPRAV src/openrouter_client.py (volitelné)
  - IMPLEMENT: lepší hlášení chyb (typy chyb), jednotné logování
  - GOTCHA: respektovat existující rozhraní get_completion

Task 4: UPRAV gui_app.py (volitelné)
  - IMPLEMENT: lepší ovládání stavu tlačítek; případně export výsledků do CSV
  - DEPENDENCIES: results_table → pandas.DataFrame → to_csv
```

### Vzory implementace a klíčové detaily
```python
# Vzor: volání OpenRouter
result = await client.get_completion(model, prompt)
if result.get("success"):
    tokens = result.get("tokens_used", 0)
else:
    # jednotné zachycení chyby
    err = result.get("error", "Unknown API error")

# Vzor: orchestrace
await asyncio.gather(*tasks)  # dbát na počet paralelních úloh vs. limity
```

### Integrační body
```yaml
KONFIG:
  - .env: OPENROUTER_API_KEY=...
  - načítat přes python-dotenv (doporučeno)

UI (Flet):
  - page.run_task pro async, kontrola disabled stavu tlačítek
```

## Validační smyčka

### Level 1: Syntax & Style
```bash
# Pokud používáte ruff/mypy (nejsou v requirements):
ruff check src/ --fix || true
mypy src/ || true
ruff format src/
```

### Level 2: Unit testy
```bash
pytest -q
# nebo cíleně
pytest tests/test_pdf_processor.py -q
pytest tests/test_test_runner.py -q
```

### Level 3: Integrační testy (manuální smoke)
```bash
# Spusťte aplikaci
python gui_app.py
# Ověřte: načtení modelů, výběr PDF, průběh a výsledky
```

### Level 4: Doménově-specifická validace
```bash
# Kontrola limitů: více PDF × více modelů – sledujte chování, limity API
# Kontrola kvality shrnutí: subjektivní hodnocení s reálnými dokumenty
```

## Závěrečná validační checklist
- [ ] Aplikace se spustí a provede testy bez chyb
- [ ] Jednotkové testy pro PDF a orchestraci pokrývají happy i error path
- [ ] Chybové stavy se zobrazují uživateli srozumitelně
- [ ] API klíč načten a používán bezpečně

---

## Anti‑patterns, kterým se vyhnout
- Nevynucovat nový pattern, pokud existuje fungující v kódu
- Neignorovat chyby HTTP a tiché pády
- Nevolat sync operace blokující UI vlákno v async kontextu
- Nehardcodovat hodnoty, které patří do .env
- Nezachytávat výjimky „holým except“ bez logování

