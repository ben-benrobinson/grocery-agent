import json
import re

import anthropic

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]

_SYSTEM = """\
You are a practical, creative meal planner.

HARD CONSTRAINT — TREE NUT ALLERGY: Never include almonds, cashews, walnuts, pecans,
pistachios, brazil nuts, macadamia, hazelnuts, pine nuts, or any other tree nut.
Peanuts (a legume) are fine if not otherwise excluded.

Planning guidelines:
- Cooking for 2 adults
- Weeknight dinners should take ≤ 60 minutes; Saturday/Sunday can be more involved
- Vary cuisines across the week for variety
- Include realistic, grab-and-go snack options
- Where possible, plan so leftovers can become another meal (e.g. roast chicken → chicken salad)

Return ONLY valid JSON — no prose, no markdown fences — in exactly this shape:
{
  "monday":    {"breakfast": "...", "lunch": "...", "dinner": "...", "snacks": ["...", "..."]},
  "tuesday":   {"breakfast": "...", "lunch": "...", "dinner": "...", "snacks": ["...", "..."]},
  "wednesday": {"breakfast": "...", "lunch": "...", "dinner": "...", "snacks": ["...", "..."]},
  "thursday":  {"breakfast": "...", "lunch": "...", "dinner": "...", "snacks": ["...", "..."]},
  "friday":    {"breakfast": "...", "lunch": "...", "dinner": "...", "snacks": ["...", "..."]},
  "saturday":  {"breakfast": "...", "lunch": "...", "dinner": "...", "snacks": ["...", "..."]},
  "sunday":    {"breakfast": "...", "lunch": "...", "dinner": "...", "snacks": ["...", "..."]}
}"""


def generate_weekly_menu(
    client: anthropic.Anthropic,
    model: str,
    preferences: str = "",
) -> dict:
    user_content = "Generate a weekly menu for me."
    if preferences.strip():
        user_content += f"\n\nExtra preferences for this week: {preferences.strip()}"

    response = client.messages.create(
        model=model,
        max_tokens=4096,
        system=_SYSTEM,
        messages=[{"role": "user", "content": user_content}],
    )

    text = response.content[0].text.strip()
    # Strip accidental markdown fences
    text = re.sub(r"^```[a-z]*\n?", "", text)
    text = re.sub(r"\n?```$", "", text)

    menu = json.loads(text)
    return menu


def format_menu_email(menu: dict) -> str:
    lines = ["YOUR WEEKLY MENU\n" + "=" * 40]
    for day in DAYS:
        data = menu.get(day, {})
        lines.append(f"\n**{day.upper()}**")
        lines.append(f"  Breakfast : {data.get('breakfast', '—')}")
        lines.append(f"  Lunch     : {data.get('lunch', '—')}")
        lines.append(f"  Dinner    : {data.get('dinner', '—')}")
        snacks = data.get("snacks", [])
        if snacks:
            lines.append(f"  Snacks    : {', '.join(snacks)}")
    return "\n".join(lines)
