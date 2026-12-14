"""Plain meanings of common HIS entry fields, for "what does this field mean" in and outside a form.

The screen inspector only gives a field's label, type and hint ("20B / 21B"), which does not explain what the field
is. These meanings are written once and reviewed, so the answer is instant and never a model guess
(owner's vendor chat, 2026-12-10: "Explain this field" only repeated the hint).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# A question about a word's meaning: "what does GSTIN mean", "drug licence ka matlab", or a bare
# "what is credit days". "What is the status of Kashi Medicos" asks for data, so the bare form allows 3 words only.
_ASKS_MEANING_RE = re.compile(
    r"\b(?:mean\w*|matlab|explain|samjha\w*|kya\s+hota|definition|stands?\s+for)\b|"
    r"^\s*(?:what(?:'s|\s+is|\s+are)|kya\s+hai)\s+(?:a\s+|an\s+|the\s+)?\S+(?:\s+\S+){0,2}\s*\??\s*$",
    re.IGNORECASE)
_LICENCE_TYPO_RE = re.compile(r"\bli[a-z]{0,3}[cs]en[cs]e\b", re.IGNORECASE)  # "lincence", "license"


@dataclass(frozen=True)
class _Term:
    pattern: str  # matched against the field label or the question
    title: str
    en: str
    hi: str


_TERMS = (
    _Term(r"drug\s*li[cs]en[cs]e|\bd\.?\s?l\.?\s*no\b|\bdl\b",
          "Drug Licence No.",
          "The drug licence number issued by the State Drug Control department. It allows the vendor to sell and "
          "distribute medicines. Wholesale licences use Form **20B** (general drugs) and **21B** (Schedule C/C1 "
          "drugs), for example `UP-VNS-20B-20411`. Copy it exactly as printed on the vendor's licence.",
          "State Drug Control department ka diya hua drug licence number. Isse vendor dawaiyan bech (sell) aur "
          "distribute kar sakta hai. Wholesale licence Form **20B** (general drugs) aur **21B** (Schedule C/C1) "
          "hote hain, jaise `UP-VNS-20B-20411`. Licence par jaisa likha hai waisa hi daalein."),
    _Term(r"\bgst(?:in)?\b",
          "GSTIN",
          "The vendor's 15-character GST Identification Number, for example `09AAFCK2211B1Z4`: 2-digit state code, "
          "10-character PAN, entity number, `Z` and a check character. It appears on the vendor's GST bills and is "
          "used for input tax credit.",
          "Vendor ka 15-character GST Identification Number, jaise `09AAFCK2211B1Z4`: 2 digit state code, 10 "
          "character PAN, entity number, `Z` aur ek check character. Yeh vendor ke GST bill par hota hai."),
    _Term(r"credit\s*(?:days?|period)",
          "Credit Days",
          "How many days after the purchase bill the vendor allows for payment, for example 30. Leave it empty if "
          "the vendor is paid on delivery.",
          "Purchase bill ke baad vendor kitne din mein payment leta hai, jaise 30. Turant payment ho to khali "
          "chhod dein."),
    _Term(r"contact\s*(?:no|number)|mobile|phone",
          "Contact Number",
          "The vendor's 10-digit mobile number for orders and payment calls.",
          "Vendor ka 10 digit mobile number, order aur payment ke liye."),
    _Term(r"pin\s*code",
          "Pincode",
          "The 6-digit postal code of the vendor's address. HIS can fill the country, state, district and city "
          "from it.",
          "Vendor ke address ka 6 digit postal code. Isse HIS country, state, district aur city bhar sakta hai."),
    _Term(r"\bstatus\b",
          "Status",
          "Active vendors can be picked in purchase orders and GRN. Inactive hides the vendor without deleting its "
          "history.",
          "Active vendor purchase order aur GRN mein dikhte hain. Inactive karne par vendor chhup jaata hai, history "
          "rehti hai."),
)
_SHORT_QUESTION_WORDS = 12


def _term_for(text: str) -> _Term | None:
    return next((t for t in _TERMS if re.search(t.pattern, text, re.IGNORECASE)), None)


def meaning(label: str, language: str = "en") -> str | None:
    """The plain meaning of a field label, or None when it is not a known term."""
    term = _term_for(label)
    if term is None:
        return None
    return term.hi if language == "hinglish" else term.en


def meaning_answer(question: str, language: str) -> str | None:
    """A complete answer to a short "what does <field> mean" question, or None."""
    text = " ".join(question.split())
    text = _LICENCE_TYPO_RE.sub("licence", text)
    # Digits mean a calculation or a record ("what is GST on 100"), which other paths answer.
    if (len(text.split()) > _SHORT_QUESTION_WORDS or re.search(r"\d", text)
            or not _ASKS_MEANING_RE.search(text)):
        return None
    term = _term_for(text)
    if term is None:
        return None
    body = term.hi if language == "hinglish" else term.en
    return f"**{term.title}**: {body}"
