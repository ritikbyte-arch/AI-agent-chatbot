"""Phase 2 capability registry (doc 29 §6.2): what the assistant can do on each screen, filtered by the user's role.

One place answers "what can you do?" (in code, never guessed by the model) and gives the intent reader a one-line
hint per screen. A screen appears only when it is in the user's HIS menu; the desks that act on it still check RBAC
and values themselves, so this list describes, it never grants.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Capability:
    route: str
    can: str          # what the assistant does on the screen, in a few words
    can_hi: str       # the same in Hinglish (female form, owner 2026-12-11)
    example: str      # one request that works today
    press: str        # the button the user presses; the assistant never does


CAPABILITIES: tuple[Capability, ...] = (
    Capability("vendor-master",
               "find vendors, show a vendor's details, fill changes (contact, email, GSTIN, licence, credit days, "
               "pincode, address, name), activate or deactivate, fill a new vendor",
               "vendor dhoondhna, details dikhana, contact/email/GSTIN/pincode jaise changes bharna, "
               "activate/deactivate karna, naya vendor bharna",
               "change SRP Group pincode to 221405", "Update / Save"),
    Capability("purchase-order",
               "start a PO for a vendor and fill item rows with quantities",
               "vendor ke liye PO shuru karna aur items ki quantity bharna",
               "create PO for SRP Group: crocin 200, dolo 650 50", "Save"),
    Capability("patient-registration",
               "fill a new patient's registration step by step and check for duplicates",
               "naye patient ka registration step by step bharna aur duplicate check karna",
               "register a new patient", "Save"),
    Capability("user-master", "fill a new HIS user", "naya HIS user bharna", "create a user for Ravi", "Save"),
    Capability("role-master", "fill a new role", "naya role bharna", "create a role Store Keeper", "Save"),
)
_BY_ROUTE = {c.route: c for c in CAPABILITIES}

_ASKS = re.compile(
    r"^\s*(?:so\s+|and\s+|ok\s+)?(?:what|which\s+(?:things|tasks))\s+(?:all\s+)?(?:can|could)\s+(?:you|u|i)\s+"
    r"(?:do|help|ask|use\s+you)\b|^\s*how\s+can\s+you\s+help\b|^\s*what\s+are\s+you\s+able\s+to\s+do\b|"
    r"\b(?:aap|tum)\s+kya\s+(?:kya\s+)?kar\s+sakt[ei]\b|\bkya\s+kya\s+kar\s+sakt[ei]\b",
    re.IGNORECASE)


def asks_capabilities(question: str) -> bool:
    return bool(_ASKS.search(question)) and len(question) <= 120


def capabilities_for(routes: Iterable[str]) -> list[Capability]:
    allowed = set(routes)
    return [c for c in CAPABILITIES if c.route in allowed]


def screen_hints(routes: Iterable[str]) -> dict[str, str]:
    """route -> what the assistant can do there, for the intent reader."""
    return {c.route: c.can for c in capabilities_for(routes)}


def capability_answer(screens: Mapping[str, str], data_titles: list[str], current_route: str | None, *,
                      hinglish: bool) -> tuple[str, list[str]]:
    """The answer to "what can you do?" for this role, plus a few follow-ups that work today."""
    caps = capabilities_for(screens)
    here = _BY_ROUTE.get(current_route or "")
    lines: list[str] = []
    if here and here.route in screens:
        lines.append(f"**Is screen ({screens[here.route]}) par:** {here.can_hi}. **{here.press}** aap khud dabayein."
                      if hinglish else
                      f"**On this screen ({screens[here.route]}):** I can {here.can}. You press **{here.press}**.")
    if caps:
        lines.append("**Screens par kaam:**" if hinglish else "**Work on screens for you:**")
        lines += [f"- {screens[c.route]}: {c.can_hi if hinglish else c.can}" for c in caps]
    if data_titles:
        lines.append(("**Live HIS data:** " if hinglish else "**Look up live HIS data:** ") + ", ".join(data_titles[:8]))
    lines.append("- Kisi bhi screen ko kholna, samjhana ya training dena (sirf aapke menu ki screens)." if hinglish else
                 "- Open, explain or train you on any screen in your menu.")
    lines.append("Main kabhi khud Save/Update nahi dabati; aap check karke dabate hain." if hinglish else
                 "I never press Save or Update myself: you check the screen and press it.")
    follow_ups = [c.example for c in ([here] if here and here.route in screens else []) + caps][:3]
    return "\n".join(lines), list(dict.fromkeys(follow_ups))
