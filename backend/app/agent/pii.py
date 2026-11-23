"""PII scrubber for web-search queries: the only text that leaves the machine (SECURITY.md I6).

Removes, before the user is even asked for permission:
- email addresses, URLs with query strings
- phone numbers (Indian mobiles, landlines, +91 forms) and internal extensions ("Ext. 2317")
- government ids: Aadhaar (12 digits), PAN (ABCDE1234F)
- student roll numbers (25AIML-A14 style) and long digit runs (account / receipt numbers)
- people's names: titled names ("Prof. Anita Mehta", "Dr. Rao"), the asking user's own name,
  and names found in the user's private documents (titled names, and "First Last (roll no.)")
The user then sees the final query and approves it, so anything the patterns miss is still
under their control.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

PLACEHOLDER = {"email": "[email]", "phone": "[phone]", "id": "[id]", "name": "[name]"}

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
URL_QUERY = re.compile(r"https?://\S+\?\S+")
EXTENSION = re.compile(r"\bext(?:ension)?\.?\s*\d{3,5}\b", re.I)
PHONE = re.compile(r"(?:(?:\+|00)91[\s-]?)?(?:\b[6-9]\d{4}[\s-]?\d{5}\b|\b0\d{2,4}[\s-]?\d{6,8}\b)")
AADHAAR = re.compile(r"\b\d{4}\s?\d{4}\s?\d{4}\b")
PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
ROLL = re.compile(r"\b\d{2}[A-Z]{2,6}-?[A-Z]?\d{1,3}\b")
LONG_DIGITS = re.compile(r"\b\d{7,}\b")
TITLE = r"(?:Prof|Dr|Mr|Mrs|Ms|Shri|Smt)\.?"
TITLED_NAME = re.compile(rf"\b{TITLE}\s+(?:[A-Z][a-z]+\.?\s+){{0,2}}[A-Z][a-z]+\b")
NAME_WITH_ROLL = re.compile(
    r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2})\s*\(\s*\d{2}[A-Z]{2,6}-?[A-Z]?\d{1,3}\s*\)"
)


def names_in_text(text: str) -> set[str]:
    """People's names that a private document makes identifiable (used to build the deny list)."""
    names = {m.group(0) for m in TITLED_NAME.finditer(text)}
    names |= {m.group(1) for m in NAME_WITH_ROLL.finditer(text)}
    out = set()
    for n in names:
        bare = re.sub(rf"^{TITLE}\s+", "", n).strip()
        out.add(n)
        if " " in bare:  # "Anita Mehta" without the title, and the surname alone
            out.add(bare)
            out.add(bare.split()[-1])
    return {n for n in out if len(n) >= 3}


def scrub(query: str, names: Iterable[str] = ()) -> str:
    text = URL_QUERY.sub("", query)
    text = EMAIL.sub(PLACEHOLDER["email"], text)
    text = EXTENSION.sub(PLACEHOLDER["phone"], text)
    text = PHONE.sub(PLACEHOLDER["phone"], text)
    text = AADHAAR.sub(PLACEHOLDER["id"], text)
    text = PAN.sub(PLACEHOLDER["id"], text)
    text = ROLL.sub(PLACEHOLDER["id"], text)
    text = LONG_DIGITS.sub(PLACEHOLDER["id"], text)
    text = TITLED_NAME.sub(PLACEHOLDER["name"], text)
    for name in sorted({n for n in names if n}, key=len, reverse=True):
        text = re.sub(rf"\b{re.escape(name)}\b", PLACEHOLDER["name"], text, flags=re.I)
    # tidy: collapse repeated placeholders and spaces
    text = re.sub(r"(\[(?:name|id|phone|email)\])(\s*\1)+", r"\1", text)
    return " ".join(text.split()).strip(" ,;:")


def only_placeholders(query: str) -> bool:
    """True if scrubbing left nothing worth searching for."""
    words = re.sub(r"\[(?:name|id|phone|email)\]", " ", query)
    return len(re.findall(r"[A-Za-z]{3,}", words)) < 2
