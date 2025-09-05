# src/constants.py
"""
Sdílené konstanty pro celý projekt.
Zabraňuje duplikaci kódu mezi src a tests.
"""

# Konfigurace
MAX_PROMPT_LENGTH = 4000  # znaky

DEFAULT_PROMPT_TEMPLATE = """Extrahuj z následujícího textu obsah vinyl cutting sheetu a vrať POUZE validní JSON podle tohoto schématu:
{{
  "source_type": "pdf",
  "source_path": "<plná cesta k PDF>",
  "album_title": "string or null",
  "tracks": [
    {{"title":"string","side":"A|B|C|D|E|F|G|H","position":1,"length_seconds":180}}
  ],
  "side_lengths": {{"A": "mm:SS", "B": "mm:SS"}}
}}
POKYNY:
- Vracej JEN JSON (bez vysvětlení, bez komentářů).
- Pole se skladbami MUSÍ být pojmenované "tracks" (ne "vinylCuttingSheets", "songs", apod.).
- Side normalizuj (např. "I/II"→"A/B", "1/2"→"A/B").
- Pozice musí být 1..n bez duplicit pro každou stranu.
- Pokud chybí délka, dej 0 do "length_seconds". NIKDY nevracej pole "length".
- "source_path" nastav přesně na: {source_path}
- Pokud v textu nic nenajdeš, vrať prázdné "tracks": []

PDF TEXT:
---
{pdf_text}
---
"""
