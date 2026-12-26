"""Code checks on Genie's tool calls that use the user's own words (D4: never trust the LLM).

The model chooses the tool calls, but some choices must follow what the USER said, which this code can see:

- Budget (D9, D40, D45): a budget the user states ("under 300", "300 के अंदर") is ALWAYS a hard cap on the
  preview, added by this code even if the model forgets it. A max_total the user never said is dropped (the
  profile budget is only a warning). Going over needs the user's agreement (judged in confirm.py).
- Kind of food (D39): if the user asked for a dessert, Genie may not put a snack or a meal in the cart unless
  the user named that dish themselves. "Choose whatever is best" chooses among desserts, or nothing.

Both reset after an order is placed. The MCP server can't do these checks (it never sees the conversation).
"""

from __future__ import annotations

import re

from ..catalogue import get_catalogue
from ..commerce import kind_for_request

MAX_TEXTS = 12


def on_user_message(state: dict, text: str) -> None:
    texts = state.setdefault("user_texts", [])
    texts.append(text or "")
    del texts[:-MAX_TEXTS]
    kind = kind_for_request(text)
    if kind:  # a new request sets the kind; "yes" or "choose for me" keeps the previous one
        state["requested_kind"] = kind


def on_placed(state: dict) -> None:
    state["user_texts"] = []
    state["cart_dish_ids"] = []  # placing an order empties the cart
    state["requested_kind"] = None
    state["budget_waived"] = None
    state["over_budget_offered"] = None


def stated_numbers(texts: list[str]) -> set[int]:
    """Numbers the user wrote: '300', 'Rs 1,500', '₹500', '1k', '1.5k'."""
    out: set[int] = set()
    for t in texts:
        for num, k in re.findall(r"(\d+(?:[.,]\d+)*)\s*(k\b)?", t.lower()):
            try:
                v = float(num.replace(",", "")) if not k else float(num.replace(",", "")) * 1000
            except ValueError:
                continue
            out.add(int(round(v)))
    return out


_DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_NUM = (r"(\d[\d,]*(?:\.\d+)?)(?![\d,.])\s*(k\b)?"
        r"(?!\s*(?:min|mins|minute|minutes|hr|hrs|hour|hours|km|kms|मिनट|घंट|किलो))")  # "within 30 minutes" is time
_CUR = r"(?:rs\.?|₹|inr|rupees?|rupay|rupaye|rupiya|रुपए|रुपये|रुपया|रुपय|रु\.?)"
# A number is a budget only when the words around it say so: "under 300", "300 ke andar", "₹300", "300 के अंदर".
_BUDGET_PATTERNS = [
    re.compile(r"(?:under|below|within|less than|lesser than|upto|up to|max|maximum|not more than|no more than|"
               r"budget(?: is| of)?|budget:)\s*" + _CUR + r"?\s*" + _NUM),
    re.compile(_CUR + r"\s*" + _NUM),
    re.compile(_NUM + r"\s*" + _CUR),
    re.compile(_NUM + r"\s*(?:ke andar|ke andr|ke under|ke niche|ke neeche|se kam|tak|max|ka budget|budget|"
               r"के अंदर|के अन्दर|के भीतर|तक|से कम|के नीचे|का बजट|बजट)"),
    re.compile(r"(?:बजट|budget)\s*" + _NUM),
]


def stated_budget(texts: list[str]) -> int | None:
    """The budget in the user's most recent message that states one ("under 300", "300 के अंदर", "₹500"), or None.
    Plain numbers ("two biryanis", "order 2") are not budgets."""
    for t in reversed(texts):
        t = (t or "").lower().translate(_DEV_DIGITS)
        found = []
        for pat in _BUDGET_PATTERNS:
            for m in pat.finditer(t):
                num, k = m.group(1), m.group(2)
                try:
                    v = float(num.replace(",", "")) * (1000 if k else 1)
                except ValueError:
                    continue
                if v >= 20:  # "2 mein" is not a budget
                    found.append((m.start(), int(round(v))))
        if found:
            return max(v for _, v in found)  # "the ₹286 one, budget 300" -> 300
    return None


def hard_cap(state: dict, args: dict) -> int | None:
    """The hard budget for this preview (D45: a budget stated in the message is ALWAYS a hard cap).
    Taken from the user's own words by code; the model's max_total is used only if code found none (it has
    already been checked against the user's numbers by check_preview)."""
    cap = stated_budget(state.get("user_texts", []))
    if cap is not None:
        return cap
    mt = args.get("max_total")
    return int(float(mt)) if mt not in (None, "") else None


def check_preview(state: dict, args: dict) -> tuple[dict, str | None]:
    """Drop a max_total the user never stated. Returns (args to use, note for the model or None)."""
    if args.get("max_total") in (None, ""):
        return args, None
    try:
        limit = int(float(args["max_total"]))
    except (TypeError, ValueError):
        return {k: v for k, v in args.items() if k != "max_total"}, "max_total ignored: not a number."
    if limit in stated_numbers(state.get("user_texts", [])):
        return args, None
    new = {k: v for k, v in args.items() if k != "max_total"}
    return new, (f"GENIE_NOTE: max_total={limit} was dropped because the user never stated that budget in this "
                 f"conversation. Only a budget the user says is a hard limit; the profile budget is only a warning.")


def check_add(state: dict, args: dict) -> str | None:
    """None if add_to_cart may run, else the reason it is refused."""
    want = state.get("requested_kind")
    dish = get_catalogue().dishes.get(str(args.get("dish_id", "")))
    if not want or not dish or dish.kind == want:
        return None
    said = " ".join(state.get("user_texts", [])).lower()
    name = dish.base_name.lower()
    if name in said or name.rstrip("s") in said or dish.id.lower() in said:
        return None  # the user named this dish themselves
    noun = {"meal": "a meal", "snack": "a snack", "dessert": "a dessert"}
    return (f"GENIE_GATE: the user asked for {noun[want]}; {dish.name} is {noun[dish.kind]}. Do not add other kinds "
            f"of food unless the user names the dish. Tell the user honestly what is (or isn't) available and ask.")


# --- Quantity (D46): the number of plates comes from the user's LATEST message, never carried over by the model ---
_QTY_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6, "saat": 7, "aath": 8,
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "सात": 7, "आठ": 8, "वन": 1, "टू": 2, "थ्री": 3,
}
# "kar do" / "de do" / "दे दो" mean "do it / give", not "two". "do you have" is English.
_DO_VERB_BEFORE = {"kar", "kr", "karo", "de", "dedo", "kara", "karwa", "karva", "bata", "dikha", "bhej", "mangwa",
                   "mangva", "laga", "rakh", "hata", "order", "place", "book", "kardo",
                   "कर", "करो", "दे", "करा", "करवा", "बता", "दिखा", "भेज", "मंगवा", "लगा", "रख", "हटा", "ऑर्डर", "प्लेस"}
_DO_ENGLISH_AFTER = {"you", "u", "we", "i", "not", "it", "that", "this", "the", "they", "a", "an"}
# "this one", "the first one", "which one": "one" as a pronoun, not a quantity.
_ONE_PRONOUN_BEFORE = {"this", "that", "the", "which", "any", "another", "no", "every", "each", "first", "second",
                       "third", "last", "other", "same", "cheaper", "cheapest", "better", "best", "spicy", "next",
                       "wala", "vala", "wali"}
_ONE_ALONE_OK_BEFORE = {"just", "only", "sirf", "bas", "keval", "it", "सिर्फ", "बस", "केवल"}  # "just one", "make it one"
_QTY_STOP_AFTER = {"please", "pls", "plz", "only", "bhi", "hi", "na", "yaar", "bro", "more", "less", "thanks"}
_NOT_QTY_AFTER = {"min", "mins", "minute", "minutes", "hr", "hrs", "hour", "hours", "km", "kms", "rs", "inr", "rupees",
                  "rupee", "rupaye", "rupay", "star", "stars", "rating", "baje", "pm", "am", "मिनट", "घंटे", "रुपए",
                  "रुपये", "बजे", "%"}
_NOT_QTY_BEFORE = {"in", "within", "under", "below", "upto", "by", "at", "rs", "₹", "inr", "budget", "rating", "level",
                   "spice", "max", "maximum", "around", "after"}
_TOKEN = re.compile(r"[^\s,.!?;:()\"'।/]+")


def stated_quantity(text: str) -> int | None:
    """The single quantity the user's message states ("one egg biryani", "वन एग बिरयानी", "for two", "make it 2",
    "sirf ek"), or None when it states none or several different ones ("2 dosas and 1 lassi")."""
    low = (text or "").lower().translate(_DEV_DIGITS)
    for pat in _BUDGET_PATTERNS:  # "under 300" and "₹500" are money, not plates
        low = pat.sub(" ", low)
    toks = _TOKEN.findall(low)
    found = set()
    for i, tok in enumerate(toks):
        prev = toks[i - 1] if i else ""
        nxt = toks[i + 1] if i + 1 < len(toks) else ""
        if tok.isdigit():
            n = int(tok)
            if 1 <= n <= 50 and nxt not in _NOT_QTY_AFTER and prev not in _NOT_QTY_BEFORE:
                found.add(n)
            continue
        n = _QTY_WORDS.get(tok)
        if n is None:
            continue
        if tok in ("do", "दो"):
            if prev in _DO_VERB_BEFORE or not nxt or nxt in _DO_ENGLISH_AFTER or nxt in _QTY_STOP_AFTER:
                continue
        elif n == 1:
            if prev in _ONE_PRONOUN_BEFORE:
                continue
            if (not nxt or nxt in _QTY_STOP_AFTER) and prev not in _ONE_ALONE_OK_BEFORE:
                continue  # "the first one please" picks a dish; "just one" is a quantity
        found.add(n)
    return found.pop() if len(found) == 1 else None


# "one more", "ek aur", "another": the number is an increase, so the model's new total is right.
_MORE_WORDS = {"more", "another", "extra", "additional", "aur", "or", "bhi", "और", "भी", "एक्स्ट्रा"}


def fix_quantity(state: dict, args: dict, user_text: str, tool: str = "add_to_cart") -> tuple[dict, str | None]:
    """Use the quantity the user's latest message states, if it states exactly one.
    add_to_cart: only for a dish not yet in the cart (add_to_cart adds on top of an existing line).
    update_cart_item: not for removals (0) or increases ("one more"). Returns (args, note or None)."""
    q = stated_quantity(user_text)
    if q is None:
        return args, None
    try:
        asked = int(args.get("quantity") if args.get("quantity") not in (None, "") else 1)
    except (TypeError, ValueError):
        return args, None
    if tool == "add_to_cart" and str(args.get("dish_id", "")) in (state.get("cart_dish_ids") or []):
        return args, None
    if tool == "update_cart_item" and (asked == 0 or set(_TOKEN.findall((user_text or "").lower())) & _MORE_WORDS):
        return args, None
    if asked == q:
        return args, None
    return dict(args, quantity=q), (f"GENIE_NOTE: quantity set to {q} (not {asked}) because that is what the user "
                                    f"said in their latest message.")


def on_cart(state: dict, data: dict) -> None:
    """Remember which dishes are in the cart, from any cart tool's result."""
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        state["cart_dish_ids"] = [str(i.get("dish_id")) for i in data["items"] if i.get("dish_id")]
