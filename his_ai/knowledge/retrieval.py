import hashlib
import math
import re
import unicodedata
from dataclasses import dataclass
from typing import Protocol

from ..security import Actor
from .catalog import Guide, Language, Release, Section

STOP_WORDS = frozenset({
    "a", "an", "and", "are", "can", "do", "for", "how", "i", "in", "is", "it", "me", "of", "on", "or", "please",
    "practice", "show", "the", "to", "what", "when", "where", "which", "with", "you", "aur", "hai", "hain", "hum",
    "ka", "kaise", "kar", "karein", "ke", "ki", "ko", "kahan", "mein", "se", "ye",
})
WORD = re.compile(r"[^\W_]+", re.UNICODE)
ABSTENTION = {
    "en": "I do not have an approved guide for this question in your current page and access scope.",
    "hinglish": "Is sawaal ke liye aapke current page aur access scope mein approved guide nahi mili.",
}


def terms(text: str) -> frozenset[str]:
    return frozenset(WORD.findall(unicodedata.normalize("NFKC", text).casefold())) - STOP_WORDS


def trigrams(word: str) -> frozenset[str]:
    padded = f"^{word}$"
    return frozenset(padded[i:i + 3] for i in range(len(padded) - 2))


def similarity(left: frozenset[str], right: frozenset[str]) -> float:
    return len(left & right) / math.sqrt(len(left) * len(right)) if left and right else 0.0


@dataclass(frozen=True)
class Page:
    feature_id: str
    route_id: str
    ui_version: str


@dataclass(frozen=True)
class Citation:
    guide_id: str
    guide_version: str
    section_id: str
    section_title: str
    source_uri: str
    language: Language
    release_version: str
    release_digest: str
    section_sha256: str


@dataclass(frozen=True)
class Answer:
    text: str
    outcome: str
    citations: tuple[Citation, ...] = ()


@dataclass(frozen=True)
class IndexedSection[GuideType]:
    guide: GuideType
    section: Section
    terms: frozenset[str]
    word_vectors: tuple[frozenset[str], ...]
    vector: frozenset[str]

    @classmethod
    def from_section(cls, guide: GuideType, section: Section):
        words = terms(" ".join((section.title, *section.keywords)))
        vectors = tuple(trigrams(word) for word in sorted(words))
        return cls(guide, section, words, vectors, frozenset().union(*vectors))

    def score(self, query_terms: frozenset[str], query_vector: frozenset[str]) -> float:
        exact = query_terms & self.terms
        fuzzy = sum(
            any(similarity(trigrams(word), vector) >= 0.63 for vector in self.word_vectors)
            for word in query_terms - exact if len(word) >= 5
        )
        if len(exact) + fuzzy < min(2, len(query_terms)) or (not exact and fuzzy < 2):
            return 0.0
        return 2 * len(exact) + fuzzy + similarity(query_vector, self.vector)


class ActiveRelease(Protocol):
    def active(self) -> tuple[str, Release]: ...


class Knowledge:
    def __init__(self, catalog: ActiveRelease):
        self.catalog = catalog
        self.index_digest: str | None = None
        self.index: tuple[IndexedSection[Guide], ...] = ()

    def answer(self, actor: Actor, page: Page | None, language: Language, query: str) -> Answer:
        abstention = Answer(ABSTENTION[language], "abstained")
        query_terms = terms(query)
        if page is None or actor.knowledge_role is None or not query_terms:
            return abstention

        digest, release = self.catalog.active()
        if digest != self.index_digest:
            self.index = tuple(IndexedSection.from_section(guide, section)
                               for guide in release.guides for section in guide.sections)
            self.index_digest = digest
        query_vector: frozenset[str] = frozenset().union(*(trigrams(word) for word in query_terms))
        candidates = [
            (entry.score(query_terms, query_vector), entry)
            for entry in self.index
            if entry.guide.tenant == actor.tenant and actor.knowledge_role in entry.guide.roles
            and entry.guide.language == language
            and Page(entry.guide.feature_id, entry.guide.route_id, entry.guide.ui_version) == page
        ]
        candidates.sort(key=lambda item: item[0], reverse=True)
        if not candidates or candidates[0][0] <= 0 or (len(candidates) > 1 and candidates[0][0] == candidates[1][0]):
            return abstention

        entry = candidates[0][1]
        citation = Citation(entry.guide.id, entry.guide.guide_version, entry.section.id, entry.section.title,
                            entry.guide.source_uri, language, release.version, digest,
                            hashlib.sha256(entry.section.text.encode()).hexdigest())
        return Answer(entry.section.text, "grounded", (citation,))
