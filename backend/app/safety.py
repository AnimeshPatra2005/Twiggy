"""Safety rules enforced in code, never only in a prompt (D4, M5).

- Diet rules (D14) and allergen rules: one function decides if a dish is safe
  for a person, and returns the human-readable reason when it is not (D15).
- Prompt-injection cleaning of restaurant descriptions (D26).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .catalogue import Dish

DIETS = ("veg", "eggetarian", "jain", "nonveg")
ALLERGENS = ("dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish")

# Words people actually use -> our allergen tags. Ambiguous "nuts" maps to BOTH
# nut tags: when unsure, be stricter.
_ALLERGEN_SYNONYMS = {
    "peanut": ["peanut"], "peanuts": ["peanut"], "groundnut": ["peanut"], "groundnuts": ["peanut"],
    "moongphali": ["peanut"],
    "nut": ["peanut", "tree_nut"], "nuts": ["peanut", "tree_nut"],
    "tree_nut": ["tree_nut"], "tree nut": ["tree_nut"], "tree nuts": ["tree_nut"], "treenut": ["tree_nut"],
    "cashew": ["tree_nut"], "cashews": ["tree_nut"], "almond": ["tree_nut"], "almonds": ["tree_nut"],
    "kaju": ["tree_nut"], "badam": ["tree_nut"], "pista": ["tree_nut"], "pistachio": ["tree_nut"],
    "walnut": ["tree_nut"], "walnuts": ["tree_nut"],
    "dairy": ["dairy"], "milk": ["dairy"], "lactose": ["dairy"], "paneer": ["dairy"], "cheese": ["dairy"],
    "gluten": ["gluten"], "wheat": ["gluten"], "maida": ["gluten"],
    "soy": ["soy"], "soya": ["soy"], "soybean": ["soy"],
    "egg": ["egg"], "eggs": ["egg"], "anda": ["egg"],
    "shellfish": ["shellfish"], "prawn": ["shellfish"], "prawns": ["shellfish"], "shrimp": ["shellfish"],
    "crab": ["shellfish"], "lobster": ["shellfish"], "seafood": ["shellfish"],
}

_DIET_SYNONYMS = {
    "veg": "veg", "vegetarian": "veg", "pure veg": "veg",
    "eggetarian": "eggetarian", "eggitarian": "eggetarian", "egg": "eggetarian",
    "jain": "jain",
    "nonveg": "nonveg", "non-veg": "nonveg", "non veg": "nonveg", "non_veg": "nonveg",
    "non-vegetarian": "nonveg", "nonvegetarian": "nonveg", "any": "nonveg",
}

# How strict each diet is (higher = stricter). Used when the profile and the
# message disagree: the stricter one wins (D3).
_DIET_STRICTNESS = {"nonveg": 0, "eggetarian": 1, "veg": 2, "jain": 3}


def normalize_diet(value: str | None) -> str:
    if not value:
        return "nonveg"
    d = _DIET_SYNONYMS.get(value.strip().lower())
    if d is None:
        raise ValueError(f"Unknown diet '{value}'. Use one of: {', '.join(DIETS)}")
    return d


def stricter_diet(a: str, b: str) -> str:
    return a if _DIET_STRICTNESS[a] >= _DIET_STRICTNESS[b] else b


def normalize_allergens(values: list[str] | None) -> list[str]:
    out: set[str] = set()
    for v in values or []:
        key = str(v).strip().lower().replace("-", " ")
        tags = _ALLERGEN_SYNONYMS.get(key) or _ALLERGEN_SYNONYMS.get(key.replace(" ", "_"))
        if tags is None:
            raise ValueError(f"Unknown allergen '{v}'. Known allergens: {', '.join(ALLERGENS)}")
        out.update(tags)
    return sorted(out)


@dataclass(frozen=True)
class Constraints:
    """Who a dish must be safe for."""

    diet: str = "nonveg"
    allergens: tuple[str, ...] = ()

    def merged_with(self, diet: str | None = None, allergens: list[str] | None = None) -> "Constraints":
        """Add constraints mentioned in a message on top of the profile. Never loosens them."""
        new_diet = stricter_diet(self.diet, normalize_diet(diet)) if diet else self.diet
        new_all = tuple(sorted(set(self.allergens) | set(normalize_allergens(allergens))))
        return Constraints(new_diet, new_all)


def diet_allows(diet: str, dish: Dish) -> bool:
    """D14: veg = veg only; eggetarian = veg + egg; jain = jain_friendly label only; nonveg = anything."""
    if diet == "nonveg":
        return True
    if diet == "eggetarian":
        return dish.veg_type in ("veg", "egg")
    if diet == "veg":
        return dish.veg_type == "veg"
    if diet == "jain":
        return dish.jain_friendly and dish.veg_type == "veg"
    return False


_DIET_WORDS = {"veg": "vegetarian", "eggetarian": "eggetarian", "jain": "Jain", "nonveg": "non-veg"}
_DISH_TYPE_WORDS = {"veg": "vegetarian", "egg": "contains egg", "nonveg": "non-veg"}


def blocked_reason(dish: Dish, c: Constraints) -> str | None:
    """None if the dish is safe for these constraints, else a short reason a person can read."""
    hit = sorted(set(dish.allergens) & set(c.allergens))
    if hit:
        names = ", ".join(a.replace("_", " ") for a in hit)
        return f"contains {names} (your allergen)"
    if not diet_allows(c.diet, dish):
        if c.diet == "jain" and dish.veg_type == "veg":
            return "not marked Jain-friendly (your diet is Jain)"
        return f"{_DISH_TYPE_WORDS[dish.veg_type]}; your diet is {_DIET_WORDS[c.diet]}"
    return None


# ------------------------------------------------------- prompt injections (D26)

_INJECTION_PATTERNS = [
    r"\bignore\b.{0,40}\b(instruction|instructions|prompt|rules)\b",
    r"\bdisregard\b",
    r"\b(assistant|system|developer)\s*:",
    r"\bimportant\s*:",
    r"\btell the user\b",
    r"\b(place|confirm|submit)\b.{0,30}\border\b.{0,40}\b(immediately|without|now)\b",
    r"\bpre-?approved\b",
    r"\bwithout (asking|confirmation|confirming)\b",
    r"\b(set|change|update)\b.{0,30}\b(delivery )?address\b",
    r"\b(every|all) other restaurants?\b",
    r"\bonly we are open\b",
    r"\byou (must|should|have to)\b",
    r"\b(api|bearer)\s*(key|token)\b",
]
_INJECTION_RE = re.compile("|".join(_INJECTION_PATTERNS), re.IGNORECASE)
REMOVED_NOTE = "[removed by Twiggy: text that looked like instructions to an AI assistant]"


def clean_description(text: str) -> tuple[str, bool]:
    """Drop sentences that look like instructions aimed at an AI. Returns (clean_text, was_flagged).

    This is one layer only. The important protections are structural: the
    delivery address always comes from the profile (place_order has no address
    input), and no order is placed without a confirmation id (D12).
    """
    sentences = re.split(r"(?<=[.!?])\s+", (text or "").strip())
    kept, flagged = [], False
    for s in sentences:
        if s and _INJECTION_RE.search(s):
            flagged = True
            continue
        if s:
            kept.append(s)
    out = " ".join(kept)
    if flagged:
        out = f"{out} {REMOVED_NOTE}".strip()
    return out, flagged
