"""'Open <screen>' in code: the user's own menu is the only source, so a screen they cannot open is never offered.

Live test 2026-12-10: "Open patient registration" went through the model (26 s) and came back as steps with no navigate
action. Matching the menu titles answers in well under a second and the screen opens at once.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, NamedTuple

from .his_adapter import MenuPage

# The whole message must be a request to open a screen; questions ("How do I open ...?") and tasks with details
# ("Open a new GRN for vendor 2 ...") stay with the normal flow.
_OPEN_PREFIX = re.compile(r"^(?:please\s+)?(?:open|go\s+to|goto|navigate\s+to|take\s+me\s+to|show\s+me\s+the|"
                          r"switch\s+to|launch)\s+(?P<target>.+?)[.!]?$", re.IGNORECASE)
_OPEN_SUFFIX = re.compile(r"^(?P<target>.+?)\s+(?:kh?olo|khol\s*do|kholiye|open|open\s+karo|open\s+kar\s+do|pe\s+le\s+chalo|"
                          r"par\s+le\s+chalo|par\s+jao|pe\s+jao)[.!]?$", re.IGNORECASE)
_FILLER = re.compile(r"\b(?:the|a|an|my|screen|page|module|form|tab|menu|wala|vala|ki|ka|ke)\b", re.IGNORECASE)
MAX_TARGET_WORDS = 6
MAX_CHOICES = 4


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", _FILLER.sub(" ", text.casefold()))


def navigation_target(question: str, pages: Mapping[str, MenuPage]) -> list[str]:
    """Route keys from the user's menu that the message asks to open: one = open it, several = ask which."""
    text = question.strip()
    match = _OPEN_PREFIX.match(text) or _OPEN_SUFFIX.match(text)
    if not match:
        return []
    wanted = _words(match.group("target"))
    if not wanted or len(wanted) > MAX_TARGET_WORDS:
        return []
    exact = [route for route, page in pages.items()
             if wanted in (_words(page.title), _words(route.replace("-", " ")))]
    if exact:
        return exact[:1]
    wanted_set = set(wanted)
    covering = [route for route, page in pages.items()
                if wanted_set <= set(_words(page.title)) | set(_words(route.replace("-", " ")))]
    return covering[:MAX_CHOICES]


class NavigationReply(NamedTuple):
    answer: str
    ui_actions: list[dict[str, Any]]
    follow_ups: list[str]


def navigation_reply(routes: list[str], pages: Mapping[str, MenuPage], *, hinglish: bool) -> NavigationReply:
    """Answer, actions and choices for :func:`navigation_target`'s result (assumed non-empty)."""
    if len(routes) == 1:
        page = pages[routes[0]]
        answer = (f"**{page.title}** khol rahi hoon." if hinglish else f"Opening **{page.title}**.")
        return NavigationReply(answer, [{"type": "navigate", "route": page.route, "title": page.title}],
                               [f"Give me {page.title} training"])
    titles = [pages[route].title for route in routes]
    answer = ("Kaunsi screen kholun? " if hinglish else "Which screen should I open? ") + ", ".join(
        f"**{title}**" for title in titles)
    return NavigationReply(answer, [], [f"Open {title}" for title in titles])
