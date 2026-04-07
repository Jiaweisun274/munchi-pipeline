"""
Munchi Menu Ingestion & Validation Pipeline
Harbor Pre-Assignment — April 2026
Jiawei Sun & Catherine Barnes, MSc Business Analytics, Aalto University

Problem: Munchi's "One Day Onboarding" promise requires converting raw,
messy restaurant menus into structured database records. Currently manual.
This pipeline automates extraction using a local LLM (llama3.2 via Ollama)
as the parsing layer, followed by a deterministic validation layer that
routes items to AUTO (push to DB) vs REVIEW (ops specialist needed).

Setup:
  1. Install Ollama: https://ollama.com
  2. Pull model: ollama pull llama3.2
  3. Ollama runs automatically in background after installation
  4. pip install requests pandas
  5. python munchi_pipeline.py
"""

import re
import json
import requests
import pandas as pd

# ============================================================
# SAMPLE MENUS — realistic messy input from restaurant owners
# Two formats to test extraction robustness
# ============================================================

SAMPLE_MENUS = {
    "Ravintola Aromi": """
LUNCH (Mon-Fri 11-14)
Soup of the day 9,50 (V, G)
Grilled salmon w/ potatoes 16.50
Chicken caesar salad - 14,00 e
Kids meal: nuggets + fries 8.50

A LA CARTE
Ribeye steak 200g ... 32,00 (add sauce +2)
Mushroom risotto 18.50 (V)
Burger + fries 15,00 / add bacon +2,50 / add egg +1,50
Dessert: Chocolate lava cake 8,00

DRINKS
House wine glass 9,00
Beer 0,5l 7,50
""",
    "Pizzeria Roma": """
PIZZAS (30cm)
Margherita 12e
Pepperoni 14e
Quattro Stagioni - 15,50
Vegetariana (V) 13,50
Extra toppings: 1,50 each
Gluten free base +2,50

PASTA
Carbonara 13,50
Bolognese 13,00
Pesto (V) 12,50

SALADS
Caprese 9,50 (V,G)
Caesar with chicken 12,00
"""
}

# ============================================================
# LLM EXTRACTION LAYER — local model via Ollama
# ============================================================

def extract_menu_with_llm(restaurant_name: str, raw_menu: str) -> list:
    """
    Uses llama3.2 running locally via Ollama to parse unstructured
    menu text into structured JSON. No API key required.

    The prompt design enforces strict schema adherence and handles
    Finnish menu conventions: comma decimals (14,50), 'e' suffix (14e),
    mixed formats, and dietary tag notation (V=vegetarian, G=gluten-free,
    L=lactose-free).

    Note: Local LLMs show extraction variance across runs — item count,
    modifier interpretation, and occasionally price parsing differ between
    identical runs. This non-determinism is documented in our experiments
    (7 runs, see submission) and motivates the validation layer.
    """
    prompt = f"""Extract ALL menu items from this raw menu text.
Return ONLY a valid JSON array. No explanation. No markdown. No extra text.
Each item must have exactly these fields:
- "item": string (item name)
- "price": float (convert "14,50" to 14.50, "14e" to 14.0, null if missing)
- "category": string (e.g. Lunch, A La Carte, Pizza, Drinks)
- "has_modifiers": boolean (true if add-ons, extras, or size options exist)
- "modifier_note": string describing modifiers, or null
- "dietary_tags": array of strings, only use V, G, or L, or empty array []

Example output format:
[{{"item": "Soup", "price": 9.50, "category": "Lunch", "has_modifiers": false, "modifier_note": null, "dietary_tags": ["V", "G"]}}]

Menu from {restaurant_name}:
{raw_menu}

Return ONLY the JSON array starting with [ and ending with ]."""

    for attempt in range(3):
        try:
            response = requests.post(
                "http://localhost:11434/api/generate",
                json={
                    "model": "llama3.2",
                    "prompt": prompt,
                    "stream": False,
                    "options": {"temperature": 0.1}
                },
                timeout=120
            )

            raw = response.json()["response"].strip()

            # Extract JSON array even if model adds surrounding text
            match = re.search(r'\[.*\]', raw, re.DOTALL)
            if match:
                raw = match.group(0)

            items = json.loads(raw)
            print(f"  (attempt {attempt + 1} succeeded)")
            return items

        except (json.JSONDecodeError, Exception) as e:
            print(f"  (attempt {attempt + 1} failed: {e}, retrying...)")
            if attempt == 2:
                print(f"  WARNING: Could not parse {restaurant_name}, skipping")
                return []


# ============================================================
# VALIDATION LAYER — deterministic business logic
# ============================================================

def validate_and_route(items: list, restaurant_name: str) -> pd.DataFrame:
    """
    Applies Munchi's business rules to route each extracted item:

    AUTO   → item is clean, push directly to database via API
    REVIEW → item has complexity flags, ops specialist must verify

    Routing flags:
    - missing_price:           price could not be extracted
    - has_modifiers:           add-ons need manual mapping to DB child tables
    - high_value:              items >€20 often have hidden complexities
    - dietary_verification:    dietary claims have legal implications in
                               Finland and require explicit confirmation

    Note: this layer catches structural complexity but NOT extraction
    accuracy errors (e.g. wrong price value). A production system would
    add a price verification layer cross-checking extracted values against
    the raw menu text.
    """
    df = pd.DataFrame(items)
    df["restaurant"] = restaurant_name
    df["price"] = pd.to_numeric(df["price"], errors="coerce")

    def get_flags(row):
        flags = []
        if pd.isna(row["price"]):
            flags.append("missing_price")
        if row.get("has_modifiers", False):
            flags.append("has_modifiers")
        if not pd.isna(row["price"]) and row["price"] > 20.0:
            flags.append("high_value")
        tags = row.get("dietary_tags", [])
        if isinstance(tags, list) and len(tags) > 0:
            flags.append("dietary_verification")
        return flags

    df["review_flags"] = df.apply(get_flags, axis=1)
    df["routing"] = df["review_flags"].apply(
        lambda f: "REVIEW" if f else "AUTO"
    )
    return df


# ============================================================
# MAIN PIPELINE
# ============================================================

def run_pipeline():
    all_results = []

    print("=" * 65)
    print("MUNCHI MENU INGESTION PIPELINE")
    print("=" * 65)

    for restaurant, raw_menu in SAMPLE_MENUS.items():
        print(f"\nProcessing: {restaurant}")
        print("-" * 45)

        # Step 1: LLM extraction
        items = extract_menu_with_llm(restaurant, raw_menu)
        if not items:
            continue
        print(f"  LLM extracted: {len(items)} items")

        # Step 2: Deterministic validation and routing
        df = validate_and_route(items, restaurant)
        all_results.append(df)

        auto = (df["routing"] == "AUTO").sum()
        review = (df["routing"] == "REVIEW").sum()
        print(f"  AUTO  path: {auto} items ({auto/len(df)*100:.0f}%)")
        print(f"  REVIEW path: {review} items ({review/len(df)*100:.0f}%)")

    if not all_results:
        print("No results — is Ollama running? Try: ollama serve")
        return None

    combined = pd.concat(all_results, ignore_index=True)

    print("\n" + "=" * 65)
    print("FULL OUTPUT")
    print("=" * 65)
    print(combined[["restaurant", "item", "price", "category",
                     "routing", "review_flags"]].to_string(index=False))

    print("\n" + "=" * 65)
    print("AGGREGATE STATISTICS")
    print("=" * 65)
    total = len(combined)
    auto_t = (combined["routing"] == "AUTO").sum()
    review_t = (combined["routing"] == "REVIEW").sum()
    print(f"Total items:            {total}")
    print(f"AUTO (no human needed): {auto_t} ({auto_t/total*100:.0f}%)")
    print(f"REVIEW (ops needed):    {review_t} ({review_t/total*100:.0f}%)")

    all_flags = [f for flags in combined["review_flags"] for f in flags]
    print("\nFlag breakdown:")
    for flag, count in pd.Series(all_flags).value_counts().items():
        print(f"  {flag}: {count} items")

    # Save output
    output_path = r"c:\Users\Jiawei\Documents\aalto\harbor\pipeline_output.csv"
    combined.to_csv(output_path, index=False)
    print(f"\nSaved to {output_path}")

    return combined


if __name__ == "__main__":
    run_pipeline()