# Munchi Menu Ingestion & Validation Pipeline

Built for the [Harbor](https://harbor.aaltoes.com) pre-assignment — April 2026.  
**Jiawei Sun & Cathrine Barnes · MSc Business Analytics, Aalto University**

---

## What This Is

Munchi is a Helsinki-based food-tech startup that promises restaurants go live on their platform in a single day. The bottleneck: converting raw, messy restaurant menus into structured database records is currently a manual process handled by Operations Specialists.

This pipeline automates that process using a two-layer architecture:

1. **LLM extraction layer** — llama3.2 running locally via Ollama parses unstructured menu text (inconsistent Finnish price formats, modifier logic, dietary tags) into a strict JSON schema
2. **Deterministic validation layer** — a Pandas rules engine applies business logic to route each item to `AUTO` (push directly to database) or `REVIEW` (Manual check needed)

## Key Finding

Across 7 runs on identical menus, the LLM extraction layer showed significant non-determinism:
- Item count varied between 10–12 for the same restaurant
- Price extraction errors occurred in 2/7 runs (29% on one item)
- AUTO routing rates ranged from 30–48%

This confirms the validation layer is not optional — it is the core product. A purely LLM-based pipeline produces inconsistent database schemas. See the [Harbor submission PDF](./Harbor_Task_Jiawei_Final.pdf) for full analysis.

---

## Setup

### Requirements
- Python 3.9+
- [Ollama](https://ollama.com) installed and running
- llama3.2 model pulled

### Install

```bash
# 1. Install Ollama from https://ollama.com
# 2. Pull the model (one-time, ~2GB download)
ollama pull llama3.2

# 3. Install Python dependencies
pip install requests pandas
```

### Run

```bash
# Ollama starts automatically after installation
# If not running, start it manually:
ollama serve

# Run the pipeline
python munchi_pipeline.py
```

---

## How It Works

### Layer 1 — LLM Extraction

```python
response = requests.post('http://localhost:11434/api/generate',
    json={'model': 'llama3.2', 'stream': False,
          'options': {'temperature': 0.1},
          'prompt': f'Extract ALL items as JSON array...{raw_menu}'})
raw = response.json()['response'].strip()
match = re.search(r'\[.*\]', raw, re.DOTALL)  # strip surrounding text
items = json.loads(match.group(0))
```

The prompt enforces a strict schema and handles Finnish price conventions:
- `"14,50"` → `14.50`
- `"14e"` → `14.0`
- `"14,00 e"` → `14.0`

### Layer 2 — Validation & Routing

Each extracted item is evaluated against four business rules:

| Flag | Trigger | Reason |
|---|---|---|
| `missing_price` | Price is null | Cannot enter DB without price |
| `has_modifiers` | Add-ons or extras exist | Modifier mapping to DB child tables requires human judgment |
| `high_value` | Price > €20 | High-value items often have hidden complexities |
| `dietary_verification` | V/G/L tags present | Dietary claims have legal implications in Finland |

Items with any flag → `REVIEW`. Items with no flags → `AUTO`.

### Sample Output

```
=================================================================
MUNCHI MENU INGESTION PIPELINE
=================================================================

Processing: Ravintola Aromi
  LLM extracted: 10 items
  AUTO  path: 5 items (50%)
  REVIEW path: 5 items (50%)

Processing: Pizzeria Roma
  LLM extracted: 11 items
  AUTO  path: 5 items (45%)
  REVIEW path: 6 items (55%)

AGGREGATE STATISTICS
Total items:            21
AUTO (no human needed): 10 (48%)
REVIEW (ops needed):    11 (52%)

Flag breakdown:
  has_modifiers: 8 items
  dietary_verification: 6 items
  high_value: 1 items
```

---

## Limitations & Next Steps

- **Price accuracy errors** — the validation layer catches structural flags but not extraction accuracy. A price verification layer cross-checking extracted values against verbatim text in the raw menu would catch these.
- **LLM non-determinism** — temperature 0.1 reduces but does not eliminate variance. Stronger models (GPT-4o, Claude Sonnet) show lower extraction variance on structured tasks.
- **Modifier schema instability** — the model sometimes expands one item with modifiers into multiple SKUs (e.g. "Burger + fries / add bacon" → 3 rows). A post-processing deduplication step would normalize this.
- **Multilingual support** — Finnish, Swedish, and English menus would be needed for Nordic expansion.

---

## Stack

- Python 3.9+
- [llama3.2](https://ollama.com/library/llama3.2) via [Ollama](https://ollama.com) (local, no API key)
- pandas
- requests
