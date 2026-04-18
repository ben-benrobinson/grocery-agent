import json
import re

import anthropic

CATEGORIES = [
    "Produce",
    "Meat & Seafood",
    "Dairy & Eggs",
    "Bread & Bakery",
    "Pantry",
    "Frozen",
    "Beverages",
    "Other",
]

_SYSTEM = """\
You are a precise grocery shopping list generator.

Given a weekly menu, produce a complete, consolidated ingredient list suitable for a
FreshDirect order. Rules:

1. Combine duplicates — if chicken breast appears across multiple meals, sum quantities.
2. Use standard US grocery units: lbs, oz, fl oz, count, bunch, bag, box, can, jar, etc.
3. Be specific enough that FreshDirect search will find the right product.
4. Categorize every item into one of: Produce, Meat & Seafood, Dairy & Eggs,
   Bread & Bakery, Pantry, Frozen, Beverages, Other.
5. Do NOT include tree nuts of any kind.
6. Omit items assumed to be in a typical pantry (salt, pepper, olive oil) unless the
   menu relies on a large or unusual quantity.

Return ONLY valid JSON — no prose, no markdown fences:
{
  "items": [
    {
      "name": "boneless skinless chicken breast",
      "quantity": "2 lbs",
      "category": "Meat & Seafood",
      "search_term": "boneless skinless chicken breast"
    }
  ]
}

"search_term" should be the ideal FreshDirect search query (concise, no brand preference)."""


def extract_shopping_list(
    client: anthropic.Anthropic,
    model: str,
    menu: dict,
) -> list[dict]:
    menu_text = json.dumps(menu, indent=2)

    response = client.messages.create(
        model=model,
        max_tokens=4096,
        system=_SYSTEM,
        messages=[{"role": "user", "content": f"Weekly menu:\n\n{menu_text}"}],
    )

    text = response.content[0].text.strip()
    text = re.sub(r"^```[a-z]*\n?", "", text)
    text = re.sub(r"\n?```$", "", text)

    data = json.loads(text)
    return data.get("items", [])


def format_shopping_list_email(items: list[dict]) -> str:
    by_cat: dict[str, list[dict]] = {}
    for item in items:
        cat = item.get("category", "Other")
        by_cat.setdefault(cat, []).append(item)

    lines = ["SHOPPING LIST\n" + "=" * 40]
    for cat in CATEGORIES:
        if cat not in by_cat:
            continue
        lines.append(f"\n**{cat}**")
        for item in by_cat[cat]:
            lines.append(f"  - {item['name']}  ({item['quantity']})")

    total = len(items)
    lines.append(f"\nTotal: {total} items")
    return "\n".join(lines)
