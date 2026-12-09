"""Source-checked, nonclinical passages for the local native HIS candidate."""

import hashlib
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .catalog import Label, Language, ScreenRoute, Section
from .native_fields import FIELD_REQUEST, SPECIFIC_FIELD, field_by_id, matching_fields
from .native_fields import REVISION as FIELD_REVISION
from .native_hinglish import PASSAGES
from .retrieval import IndexedSection, terms, trigrams
from .workflow_catalog import WorkflowGuide, WorkflowRelease

NativeRoute = Literal["dashboard", "patient-registration", "staff-chat", "stock-receiving", "opd-appointment",
                      "opd-billing", "ipd-billing", "ipd-admission"]
REVISION = "his-screen-guide-v4"
MAX_GUIDE_SOURCES = 3
GUIDE_EVIDENCE_LIMIT = 2200
NEXT_QUESTION: dict[Language, str] = {"en": "What should I do next?", "hinglish": "Phir kya?"}


class GuidePointer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    route: ScreenRoute
    section: Label
    revision: Label
    relatedSections: list[Label] = Field(default_factory=list, max_length=MAX_GUIDE_SOURCES - 1)

# Source references are checked out with HIS. These passages describe screens, never records.
GUIDES: dict[NativeRoute, tuple[Section, ...]] = {
    "dashboard": (
        Section(id="overview", title="Dashboard · Activity cards", keywords=("dashboard activity cards",),
                text="Dashboard is the HIS landing screen. It groups activity cards for visits, admission and discharge, collections, and lab work. Use your HIS menu to open a module and work with individual records."),
    ),
    "patient-registration": (
        Section(id="form", title="Patient Registration · Form and validation", keywords=("registration form validation", "required fields mandatory name dob"),
                text="The registration form requires Title, First Name, DOB, Gender, a 10-digit self contact number, Country, State, District, City and Corporate. If you choose an ID proof type, its number is required. Verify the information before choosing Create or Update in HIS."),
        Section(id="lookup", title="Patient Registration · Patient form and search", keywords=("patient form search uhid",),
                text="Use the UHID field or Search Old Patient for an existing registration. For a new patient, complete demographics, contact, location and corporate fields before reviewing the form."),
        Section(id="uhid", title="Patient Registration · UHID identifier", keywords=("uhid", "patient identifier"),
                text="UHID is the identifier HIS uses to find an existing patient registration. Enter it in the Patient Registration lookup and verify the match before working with a record."),
        Section(id="duplicate", title="Patient Registration · Duplicate check", keywords=("duplicate duplicates check existing patient",),
                text="If you already have the UHID, enter it in the search field and press Enter. Use Search Old Patient for the search form. Confirm the match in HIS before creating a new registration."),
        Section(id="sample-practice", title="Patient Registration · Sample practice form",
                keywords=("fictional practice example first name", "fill sample values"),
                text="In the HIS AI walkthrough, choose Practice now and Fill sample values. The practice First Name is Practice. You can use the practice exercise without a UHID. Select Check practice to validate the sample in the exercise."),
    ),
    "staff-chat": (
        Section(id="new-chat", title="Staff Chat · New chat and Search staff", keywords=("new chat search staff directory start", "message colleague conversation"),
                text="Open Staff Chat and select New chat. Use Search staff in the Staff directory and select an available colleague. Check the recipient before writing a message."),
        Section(id="search", title="Staff Chat · Search conversations", keywords=("existing earlier conversation history search conversations", "old thread locate previous"),
                text="Use Search conversations on the Conversations tab to find an existing thread. Open a matching conversation to view the messages available to you."),
        Section(id="overview", title="Staff Chat · Conversation list and staff directory", keywords=("conversation list staff directory",),
                text="Staff Chat shows conversations available to your current HIS scope. Use Search conversations to find a thread or choose New chat to open the Staff directory."),
    ),
    "stock-receiving": (
        Section(id="header", title="Stock Receiving · Receiving header and items", keywords=("receiving header and items vendor",),
                text="Start with the permitted receiving store and Vendor. Choose the supporting document under Receiving Against and review the received item lines before saving a draft."),
        Section(id="invoice", title="Stock Receiving · Vendor and Receiving Against", keywords=("vendor and receiving against invoice date number", "required fields supplier bill"),
                text="Select the Vendor and choose Invoice under Receiving Against. Invoice No and Invoice Date are required for invoice-based receiving. Review the supporting document and item lines."),
        Section(id="items", title="Stock Receiving · Reviewing item lines", keywords=("stock receiving item lines quantity packing batch expiry",),
                text="Check the Item Name, QTY, Packing, MRP and Rate against the supporting document. Medical items require Batch No. Items marked as expirable require Exp. Date. After reviewing an item, use Add Line or Update Line in HIS."),
        Section(id="draft", title="Stock Receiving · Save Draft and Post", keywords=("save draft and post posting", "pending receipt finalize review"),
                text="Save Draft keeps a receipt for review. Posting is a separate HIS action that makes stock active. Review document and item details before posting."),
    ),
    "opd-appointment": (
        Section(id="slot", title="OPD Appointment · Selecting a slot", keywords=("available slots select doctor opd appointment", "browse time schedule date booking"),
                text="On OPD Appointment, select the branch and Doctor. Open Get Available Appointment slots, choose the date, and select a slot in the Appointment Slots dialog. Check that the chosen date and time appear in the Slots field before continuing."),
        Section(id="review", title="OPD Appointment · Reviewing the booking", keywords=("appointment form review booking visit type source payment", "save without payment amount corporate"),
                text="Before saving an OPD appointment, review the patient details, branch, doctor, slot, Source Type and Visit Type. Check the displayed amount and the save or payment controls available in your HIS session."),
    ),
    "opd-billing": (
        Section(id="overview", title="OPD Billing · Review an outpatient bill", keywords=("opd billing workflow overview", "outpatient bill walkthrough"),
                text="In Patient OPD Billing, verify the patient using the lookup or Search Old Patient. Review the OPD Billing tab for Corporate, Insurance Company and service selection. Open OPD Document to review the documents required for the workflow."),
    ),
    "ipd-billing": (
        Section(id="overview", title="IPD Billing · Find the correct admission", keywords=("ipd billing workflow overview", "inpatient bill find admission"),
                text="In IPD Billing, narrow the list using Search By, Status and Search Value. Confirm the correct admission before reviewing the billing area. The search filters do not change the bill."),
    ),
    "ipd-admission": (
        Section(id="overview", title="IPD Admission · Review the admission form", keywords=("ipd admission workflow overview", "inpatient admission steps"),
                text="Review Patient Details, then open the IPD Admission tab for the primary doctor, billing type, room and bed, date and time. Review the IPD Document tab for required documents. HIS validates the details and checks the bed before continuing the save workflow."),
    ),
}

def translate(route: NativeRoute, section: Section) -> Section:
    text, keywords = PASSAGES[(route, section.id)]
    return Section(id=section.id, title=section.title, text=text, keywords=(*section.keywords, *keywords))


INDEX: dict[Language, dict[str, tuple[IndexedSection[str], ...]]] = {
    "en": {route: tuple(IndexedSection.from_section(route, section) for section in sections)
           for route, sections in GUIDES.items()},
    "hinglish": {route: tuple(IndexedSection.from_section(route, translate(route, section)) for section in sections)
                 for route, sections in GUIDES.items()},
}

OVERVIEWS: dict[str, str] = {"dashboard": "overview", "patient-registration": "lookup", "staff-chat": "overview",
                                    "stock-receiving": "header", "opd-appointment": "slot", "opd-billing": "overview",
                                    "ipd-billing": "overview", "ipd-admission": "overview"}
FOLLOW_UPS: dict[Language, dict[str, tuple[str, ...]]] = {"en": {
    "dashboard": ("Which screens can I open?", "What do the Dashboard activity cards show?"),
    "patient-registration": ("Which registration fields are required?", "How do I check for duplicates?"),
    "staff-chat": ("How do I start a Staff Chat conversation?", "How do I find an earlier Staff Chat conversation?"),
    "stock-receiving": ("Which fields are required for a Stock Receiving invoice?", "What is a Stock Receiving draft?"),
    "opd-appointment": ("How do I select an OPD appointment slot?", "What should I review before saving an OPD appointment?"),
    "opd-billing": ("What is the Corporate field in OPD Billing?", "Give me OPD Billing training"),
    "ipd-billing": ("What is the Search Value field in IPD Billing?", "Give me IPD Billing training"),
    "ipd-admission": ("Which Room Type field should I check in IPD Admission?", "Give me IPD Admission training"),
}, "hinglish": {
    "dashboard": ("Dashboard par activity cards kya dikhate hain?", "Is screen ko samjhao"),
    "patient-registration": ("Patient Registration mein kaun se fields zaroori hain?", "Duplicate registration kaise check karein?"),
    "staff-chat": ("Staff Chat mein nayi baat kaise shuru karein?", "Staff Chat mein purani baat kaise dhundhein?"),
    "stock-receiving": ("Stock Receiving mein invoice ke liye kya zaroori hai?", "Stock Receiving ka draft kya hota hai?"),
    "opd-appointment": ("OPD appointment ka slot kaise chunein?", "OPD appointment mein save karne se pehle kya review karein?"),
    "opd-billing": ("OPD Billing mein Corporate field kya hai?", "OPD Billing ki training do"),
    "ipd-billing": ("IPD Billing mein Search Value field kya hai?", "IPD Billing ki training do"),
    "ipd-admission": ("IPD Admission mein Room Type field kya hai?", "IPD Admission ki training do"),
}}
NEXT_SECTIONS: dict[tuple[str, str], str] = {
    ("patient-registration", "lookup"): "form",
    ("stock-receiving", "invoice"): "items",
    ("stock-receiving", "items"): "draft",
    ("opd-appointment", "slot"): "review",
}
NEXT_REQUEST = re.compile(
    r"(?:what should i do next|what comes next|what next|what['’]s next|next step|and then|phir kya)[?.!]*",
    re.IGNORECASE,
)
CONTEXTUAL_QUESTION = re.compile(
    r"(?:(?:(?:can you|could you|please) )?(?:(?:explain|summarize|clarify) (?:it|that|this)(?: .{1,50})?|"
    r"(?:give|show) me (?:a |an )?(?:simple |worked |practice )?example(?: of (?:it|that|this))?|"
    r"say (?:it|that|this) in plain english)|"
    r"why is (?:it|that|this) (?:required|needed|important|optional)|what should i enter there|"
    r"(?:isko|ise) (?:(?:simple|aasan|asaan) (?:shabdon|bhasha) mein )?samjha(?:o|iye)|"
    r"(?:iska|is ka) (?:summary|saar) (?:do|batao))[?.!]*",
    re.IGNORECASE,
)
CONVERSATIONAL_FOLLOW_UP = re.compile(
    r"(?:(?:and|but|so|also|what if|what about|suppose)\b|"
    r"(?:what|how|why|when|can|could|do|does|would|should|is|are)\b[^?!.]*\b(?:that|it|those|them|there|still|instead)\b)",
    re.IGNORECASE,
)
LEARNING_REQUEST = re.compile(
    r"\b(?:walk me through|walkthrough|from start to finish|teach me|training|tutorial|step by step|"
    r"train me|guid(?:e)? me|sikhao|sample example)\b",
    re.IGNORECASE,
)
PRACTICE_EXAMPLE = re.compile(r"\b(?:fictional|practice|practising|practicing|sample)\b", re.IGNORECASE)
LIVE_QUESTION = re.compile(
    r"\b(?:how many|how much|today|tomorrow|yesterday|right now|live data|current (?:balance|stock)|"
    r"aaj|kal|abhi|kitne|kitni|kitna|"
    r"patient (?:(?:ka|ki|ke) )?(?:details?|records?|reports?|history|info(?:rmation)?))\b|\b\d{4,}\b", re.IGNORECASE,
)
PAGE_OVERVIEW = re.compile(
    r"(?:(?:explain|describe|tell me about) this (?:screen|page)|is (?:screen|page) ko samjhao)[?.!]*",
    re.IGNORECASE,
)
PAGE_HELP = re.compile(
    r"(?:(?:what (?:should|can) i (?:check|do) (?:on|in)|help me with) "
    r"(?:this|the current) (?:screen|page|form))[?.!]*",
    re.IGNORECASE,
)
TOPIC_REQUEST = re.compile(r"(?:explain the guide section|guide section samjhao) (.+?)[?.!]*", re.IGNORECASE)


def topic_question(section: Section, language: Language) -> str:
    prefix = "Guide section samjhao" if language == "hinglish" else "Explain the guide section"
    return f"{prefix} {section.title}"


def screen_name(label: str) -> re.Pattern[str]:
    words = re.findall(r"[^\W_]+", label)
    if not words:
        return re.compile(r"(?!)")
    return re.compile(r"\b" + r"[\W_]+".join(map(re.escape, words)) + r"\b", re.IGNORECASE)


SCREEN_NAMES: dict[str, re.Pattern[str]] = {route: screen_name(route) for route in GUIDES}


def mentioned_routes(query: str, names: dict[str, re.Pattern[str]], menu_titles: dict[str, str]) -> set[str]:
    matches = {(match.start(), match.end(), route)
               for entries in (names, {route: screen_name(title) for route, title in menu_titles.items()})
               for route, pattern in entries.items() for match in pattern.finditer(query)}
    return {route for start, end, route in matches if not any(
        other_start <= start and end <= other_end and (start, end) != (other_start, other_end)
        for other_start, other_end, _ in matches
    )}


def grounded(route: str, section: Section, language: Language, guide: WorkflowGuide | None = None,
             release_digest: str | None = None) -> dict:
    follow_ups: tuple[str, ...] = ()
    reference = {"title": section.title, "revision": REVISION, "section": section.id, "language": language,
                 "sha256": hashlib.sha256(section.model_dump_json().encode()).hexdigest()}
    if guide is not None and release_digest is not None:
        reference.update(revision=f"published-{release_digest}", releaseSha256=release_digest,
                         sourcePath=f"{guide.source_file}#L{guide.source_line}", sourceRevision=guide.source_revision)
    else:
        follow_ups = FOLLOW_UPS[language][route]
        field = field_by_id(route, section.id)
        if field is not None:
            reference.update(revision=FIELD_REVISION, sourcePath=field.source, excerpt=section.text)
        if (route, section.id) in NEXT_SECTIONS:
            follow_ups = (NEXT_QUESTION[language], *follow_ups)
    return {"outcome": "grounded", "route": route, "text": section.text, "followUps": follow_ups,
            "reference": reference}


def retrieve(routes: set[str], query: str, context_route: str | None = None,
             previous_guide: GuidePointer | None = None, *, language: Language = "en",
             published: tuple[str, WorkflowRelease] | None = None, combine_sections: bool = False,
             menu_titles: dict[str, str] | None = None) -> dict:
    abstained = {"outcome": "abstained"}
    if LIVE_QUESTION.search(query):
        return abstained
    index = {route: sections for route, sections in INDEX[language].items() if route in routes}
    published_guides: dict[str, WorkflowGuide] = {}
    names = SCREEN_NAMES | {route: screen_name(route) for route in routes - SCREEN_NAMES.keys()}
    release_digest = None
    if published is not None:
        release_digest, release = published
        names.update({guide.route: screen_name(guide.route) for guide in release.guides})
        published_routes = {guide.route for guide in release.guides}
        index = {route: sections for route, sections in index.items() if route not in published_routes}
        published_guides = {guide.route: guide for guide in release.guides
                            if guide.language == language and guide.route in routes}
        index.update({route: tuple(IndexedSection.from_section(route, section) for section in guide.sections)
                      for route, guide in published_guides.items()})
    named_routes = mentioned_routes(query, names, menu_titles or {})
    if named_routes - index.keys():
        return abstained

    def answer(route: str, section: Section, *related: Section) -> dict:
        guide = published_guides.get(route)
        result = grounded(route, section, language, guide, release_digest)
        if related:
            references = [result["reference"] | {"excerpt": section.text}]
            for other in related:
                reference = grounded(route, other, language, guide, release_digest)["reference"]
                references.append(reference | {"excerpt": other.text})
            result["references"] = references
            if NEXT_SECTIONS.get((route, section.id)) in {item.id for item in related}:
                result["followUps"] = tuple(item for item in result["followUps"] if item != NEXT_QUESTION[language])
        if combine_sections:
            covered = {section.id, *(item.id for item in related)}
            next_id = NEXT_SECTIONS.get((route, section.id)) if guide is None else None
            next_section = next((entry.section for entry in index[route]
                                 if entry.section.id == next_id and entry.section.id not in covered), None)
            if next_section is not None:
                result["nextAction"] = {"kind": "continue", "section": next_section.id,
                                        "label": next_section.title.split(" · ")[-1], "question": NEXT_QUESTION[language]}
            elif guide is not None:
                last = max(i for i, entry in enumerate(index[route]) if entry.section.id in covered)
                topic = next((entry.section for entry in index[route][last + 1:]
                              if len(topic_question(entry.section, language)) <= 140), None)
                if topic is not None:
                    result["nextAction"] = {"kind": "topic", "section": topic.id,
                                            "label": topic.title.split(" · ")[-1],
                                            "question": topic_question(topic, language)}
        return result

    if topic := TOPIC_REQUEST.fullmatch(query):
        topic_matches = [(route, entry.section) for route in named_routes or index.keys()
                         for entry in index[route] if entry.section.title.casefold() == topic[1].casefold()]
        return answer(*topic_matches[0]) if len(topic_matches) == 1 else abstained
    if PAGE_HELP.fullmatch(query):
        if context_route is None or context_route not in index:
            return abstained
        choices = [prompt for entry in index[context_route]
                   if len(prompt := topic_question(entry.section, language)) <= 140][:3]
        if not choices:
            return abstained
        title = (menu_titles or {}).get(context_route) or context_route.replace("-", " ").title()
        text = (f"{title} mein kya check karna hai? Ek topic chunein."
                if language == "hinglish" else f"What would you like to check in {title}? Choose a guide topic.")
        return {"outcome": "clarification", "route": context_route, "text": text, "followUps": choices}

    if NEXT_REQUEST.fullmatch(query):
        if (previous_guide is None or previous_guide.revision != REVISION or previous_guide.route not in index
                or previous_guide.route in published_guides):
            return abstained
        route = previous_guide.route
        section_id = NEXT_SECTIONS.get((route, previous_guide.section))
        if section_id is None:
            return abstained
        section = next(entry.section for entry in index[route] if entry.section.id == section_id)
        return answer(route, section)
    simple_follow_up = CONTEXTUAL_QUESTION.fullmatch(query)
    conversational = combine_sections and CONVERSATIONAL_FOLLOW_UP.match(query)
    if (simple_follow_up or conversational) and previous_guide is not None and named_routes <= {previous_guide.route}:
        route = previous_guide.route
        if route not in index:
            return abstained
        by_id = {entry.section.id: entry.section for entry in index[route]}
        revision = f"published-{release_digest}" if route in published_guides else REVISION
        if previous_guide.revision == FIELD_REVISION and route not in published_guides:
            previous_fields = [field_by_id(route, field) for field in (previous_guide.section, *previous_guide.relatedSections)]
            if any(field is None for field in previous_fields):
                return abstained
            revision = FIELD_REVISION
            sections = (field.section(route, language) for field in previous_fields if field is not None)
            by_id = {section.id: section for section in sections}
        if previous_guide.revision != revision:
            return abstained
        related = previous_guide.relatedSections if combine_sections else []
        requested = (previous_guide.section, *related)
        if len(set(requested)) != len(requested) or any(section_id not in by_id for section_id in requested):
            return abstained
        practice = by_id.get("sample-practice") if route == "patient-registration" and revision == REVISION else None
        if combine_sections and practice and PRACTICE_EXAMPLE.search(query):
            return answer(route, practice) | {"synthesis_task": "practice"}
        if conversational and route not in published_guides:
            fields = matching_fields(route, query)
            if fields and any(field.section(route, language).id not in requested for field in fields):
                first_field, *other_fields = [field.section(route, language) for field in fields[:MAX_GUIDE_SOURCES]]
                return answer(route, first_field, *other_fields)
        if conversational and route in published_guides:
            topics = [section for section in by_id.values() if any(
                len(terms(label)) >= 2 and screen_name(label).search(query)
                for label in (section.title.split(" · ")[-1], *section.keywords)
            )]
            if len(topics) == 1 and topics[0].id not in requested:
                return answer(route, topics[0])
        primary, *others = (by_id[section_id] for section_id in requested)
        if others and len(primary.text) + sum(len(section.text) for section in others) > GUIDE_EVIDENCE_LIMIT:
            return abstained
        result = answer(route, primary, *others)
        if conversational and not simple_follow_up:
            result["synthesis_task"] = "continue"
        return result
    if PAGE_OVERVIEW.fullmatch(query):
        if context_route is None or context_route not in index:
            return abstained
        guide = published_guides.get(context_route)
        overview = guide.overview if guide else OVERVIEWS[context_route]
        section = next(entry.section for entry in index[context_route] if entry.section.id == overview)
        return answer(context_route, section)

    learning_routes = named_routes
    if not learning_routes and context_route is not None and context_route in index and context_route != "dashboard":
        learning_routes = {context_route}
    if combine_sections and len(learning_routes) == 1 and LEARNING_REQUEST.search(query) and not SPECIFIC_FIELD.search(query):
        route = next(iter(learning_routes))
        guide = published_guides.get(route)
        by_id = {entry.section.id: entry.section for entry in index[route]}
        start = by_id[guide.overview if guide else OVERVIEWS[route]]
        later_sections = [section for section in guide.sections if section.id != start.id] if guide else []
        next_id = NEXT_SECTIONS.get((route, start.id))
        if not guide and next_id is not None:
            later_sections = [by_id[next_id]]
        walkthrough_sections: list[Section] = []
        remaining = GUIDE_EVIDENCE_LIMIT - len(start.text)
        for section in later_sections:
            if len(section.text) <= remaining:
                walkthrough_sections.append(section)
                remaining -= len(section.text)
                if len(walkthrough_sections) == MAX_GUIDE_SOURCES - 1:
                    break
        return answer(route, start, *walkthrough_sections) | {"synthesis_task": "walkthrough"}
    if FIELD_REQUEST.search(query):
        field_routes = named_routes or ({context_route} if context_route and context_route != "dashboard" else set(index))
        field_matches = {route: fields for route in sorted((field_routes & index.keys()) - published_guides.keys())
                         if (fields := matching_fields(route, query))}
        if len(field_matches) == 1:
            route, fields = next(iter(field_matches.items()))
            primary, *others = [field.section(route, language) for field in fields[:MAX_GUIDE_SOURCES]]
            return answer(route, primary, *(others if combine_sections else []))
        if field_matches or (SPECIFIC_FIELD.search(query) and not field_routes & published_guides.keys()):
            return abstained
    candidate_routes = named_routes & index.keys() if named_routes else index.keys()
    query_terms = terms(query) - {"get", "help", "need", "selected", "tell", "want", "would"}
    vector: frozenset[str] = frozenset().union(*(trigrams(word) for word in query_terms))
    candidates = []
    for route in sorted(candidate_routes):
        for entry in index[route]:
            score = entry.score(query_terms, vector)
            if score > 0:
                exact_phrase = any(query_terms == terms(label) for label in (entry.section.title, *entry.section.keywords))
                score += 0.2 * (route == context_route) + 100 * exact_phrase
                candidates.append((score, route, entry))
    candidates.sort(key=lambda candidate: candidate[0], reverse=True)
    if not candidates:
        return abstained
    score, route, first = candidates[0]
    ambiguous = len(candidates) > 1 and score - candidates[1][0] < 0.25
    if ambiguous and (not combine_sections or candidates[1][1] != route):
        return abstained
    if not combine_sections:
        return answer(route, first.section)

    topic_terms = query_terms - terms(route) - {"before", "after", "first", "then", "should", "need", "step", "steps"}
    covered = topic_terms & first.terms
    remaining = GUIDE_EVIDENCE_LIMIT - len(first.section.text)
    other_sections = []
    for _, other_route, entry in candidates[1:]:
        novel = (topic_terms & entry.terms) - covered
        if other_route == route and novel and len(entry.section.text) <= remaining:
            other_sections.append(entry.section)
            remaining -= len(entry.section.text)
            covered |= novel
            if len(other_sections) == MAX_GUIDE_SOURCES - 1:
                break
    return abstained if ambiguous and not other_sections else answer(route, first.section, *other_sections)
