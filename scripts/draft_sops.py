"""Draft an SOP for every HIS screen as a candidate platform-guidance release, plus review documents per module.

Facts come from code: the platform catalog (fields, buttons, yup rule messages; scripts/extract_platform_knowledge.py)
and the process pipelines (his_ai/training.py). The human part (purpose, users, prerequisites, tip) comes from
scripts/sop_profiles.py. Screens that already have a reviewed guide in fixtures/native/ are skipped.

Nothing here is published. A module owner reviews docs/SOP_Drafts/<module>.md, corrections go into
sop_profiles.py, the drafts are regenerated, and the release is staged and published with a review record:

    .venv/Scripts/python.exe scripts/draft_sops.py
    .venv/Scripts/python.exe -m his_ai.knowledge.workflow_catalog --catalog <dir> stage fixtures/native/sop-drafts.json
    .venv/Scripts/python.exe -m his_ai.knowledge.workflow_catalog --catalog <dir> publish <digest> --review-record <file>
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sop_profiles import NOT_DRAFTED, PROFILES, Profile

from his_ai.knowledge.workflow_catalog import WorkflowRelease
from his_ai.training import PIPELINES

CATALOG = ROOT / "fixtures" / "native" / "full_platform_knowledge.json"
MANIFEST = ROOT / "fixtures" / "native" / "sop-drafts.json"
REVIEW_DIR = ROOT / "docs" / "SOP_Drafts"
VERSION = "platform-sop-draft-1"
MAX_SECTION = 2100
SOURCE_PATTERN = re.compile(r"^HIS_Frontend/src/(?:[a-zA-Z0-9_-]+/)+[a-zA-Z0-9_.-]+\.tsx?$")

_NOISE = re.compile(
    r"^(?:enter|select|search|type to|choose|dd-mm|auto-filled|please enter|name or|find a|filter|popup|"
    r"breadcrumb)\b|^(?:e\.g\.|#|\d)|\bmasters$|@|\.com\b|\.\.\.|…|�|"
    r"^(?:all|x|cancel|delete|print|close|save|status|granted|clear|active|inactive|approve|remaining|abc|let)$",
    re.IGNORECASE,
)
_CODE_NAME = re.compile(r"^[a-z]+[A-Z]\w*$")  # a code identifier such as firstName, not a label
_SAVE = re.compile(r"^(?:save|create|submit|update|post)\b", re.IGNORECASE)
_REQUIRED = re.compile(r"\b(?:is|are) (?:required|mandatory)\b|^please (?:select|enter)\b", re.IGNORECASE)


def git_blob_sha1(path: Path) -> str:
    """The file's git object ID: a 40-hex content fingerprint reviewers can match to the code they read."""
    data = path.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:90] or "his"


def clean_fields(labels: list[str]) -> list[str]:
    out: list[str] = []
    for label in labels:
        text = " ".join(str(label).split()).strip(" *:")
        if 2 <= len(text) <= 40 and not _NOISE.search(text) and not _CODE_NAME.match(text) and text not in out:
            out.append(text)
    return out


def plain(text: str) -> str:
    """Section text must be plain: no markup brackets or links."""
    return text.replace("<", "less than ").replace(">", "more than ").replace("://", " ")


def clip(text: str) -> str:
    text = plain(text).strip()
    if len(text) <= MAX_SECTION:
        return text
    cut = text[:MAX_SECTION].rsplit("\n", 1)[0]
    return cut + "\n(More rules on screen.)"


def fix_for(message: str, field: str) -> str:
    low = message.lower()
    if m := re.search(r"(\d+)\s*digits?", low):
        return f"enter exactly {m.group(1)} digits, numbers only, no spaces or country code"
    if m := re.search(r"(?:cannot exceed|max(?:imum)?(?: of)?|up to|not more than)\s*(\d+)\s*char", low):
        return f"shorten it to {m.group(1)} characters or fewer"
    if "email" in low:
        return "use the format name@domain.com"
    if _REQUIRED.search(message) or "required" in low:
        return f"fill in or select {field or 'the field'} (marked with a star)"
    if re.search(r"\b(?:greater|more than|at least|minimum|positive)\b", low):
        return "enter a larger value, as the message says"
    if re.search(r"\b(?:less than|cannot exceed|not exceed|maximum)\b", low):
        return "enter a smaller value, as the message says"
    if re.search(r"\b(?:date|before|after)\b", low):
        return "check the dates against each other"
    if re.search(r"\b(?:number|numeric|whole)\b", low):
        return "enter numbers only"
    return "correct the value as the message says"


_SUBJECT = re.compile(r"^(?:please (?:select|enter) (?:an? |the )?)?(.+?)(?: (?:is|are) (?:required|mandatory))?$",
                      re.IGNORECASE)


def required_fields(rules: list[dict[str, Any]]) -> list[str]:
    """Name required fields by their own messages ("Slab name is required" -> "Slab name"), not by the parsed key,
    because one schema file can hold several forms whose keys the extractor cannot always tell apart."""
    out: list[str] = []
    for rule in rules:
        for message in rule["messages"]:
            if _REQUIRED.search(message) and (m := _SUBJECT.match(message.strip().rstrip("."))):
                name = m.group(1).strip()
                name = name[:1].upper() + name[1:]
                if 2 <= len(name) <= 40 and name not in out:
                    out.append(name)
    return out


def save_button(actions: list[str], kind: str) -> str:
    for action in actions:
        if _SAVE.match(action):
            return action
    return "Create (Update when editing)" if kind == "master" else "Save"


def steps_text(title: str, kind: str, required: list[str], actions: list[str]) -> str:
    save = save_button(actions, kind)
    req = ", ".join(required[:10]) if required else "the fields marked with a star"
    extra = [a for a in actions if not _SAVE.match(a) and a.lower() not in {"cancel", "close", "search"}][:5]
    steps: list[str]
    if kind == "master":
        steps = [
            f"Open {title} from the menu.",
            f"Fill the required fields: {req}.",
            "Set Status to Active so other screens can use the record (Inactive hides it without deleting).",
            f"Click {save}. HIS checks the rules and your rights; read the message it shows.",
            ("To change a record, find it in the list (search starts at 2 letters), click Edit, change it and click "
            "Update. Cancel clears the form without saving."),
        ]
    elif kind == "transaction":
        steps = [
            f"Open {title} from the menu.",
            ("Search first (patient by UHID or mobile, or the existing document) so you work on the right record and "
            "avoid duplicates."),
            f"Fill the required fields: {req}.",
            f"Check the values and totals, then click {save}.",
            "Print or note the number HIS gives, and continue with the next step of the process.",
        ]
    elif kind == "approval":
        steps = [
            f"Open {title} from the menu.",
            "Set the filters (branch, dates, status) and click Search to list pending requests.",
            "Open a request and check the amount, reason and patient or document details.",
            "Click Approve and add an approval remark, or Cancel and give the reason.",
            "Approved requests move to the next step of the process; you can approve only within your limit.",
        ]
    elif kind == "results":
        steps = [
            f"Open {title} from the menu.",
            "Find the sample by UHID or by scanning the barcode (press Enter), or filter by date.",
            "Open the test and enter or check the results and remarks.",
            f"Click {save}, then print the report when it is approved.",
        ]
    elif kind == "report":
        steps = [
            f"Open {title} from the menu.",
            "Choose the filters (branch, dates, doctor or status) and search.",
            "Review the figures; open a row for details where available.",
            "Print or export if you need a copy. Numbers follow your branch and rights.",
        ]
    elif kind == "settings":
        steps = [
            f"Open {title} from the menu.",
            "Choose the branch, department or doctor the setting is for.",
            f"Set the options ({req} where marked required).",
            f"Click {save}. The change affects other screens, so tell the users who depend on it.",
        ]
    else:  # mapping
        steps = [
            f"Open {title} from the menu.",
            "Choose the record to map (role, group, process or test).",
            "Select or order the items to link, as the screen shows.",
            f"Click {save}. Users may need to sign in again to see access or menu changes.",
        ]
    if extra:
        steps.append("Other buttons: " + ", ".join(extra) + ".")
    return "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1))


def build() -> tuple[dict[str, Any], dict[str, list[dict[str, Any]]], list[str]]:
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    screens = {s["route"]: s for s in catalog["screens"]}
    reviewed = {
        guide["route"]
        for path in (ROOT / "fixtures" / "native").glob("*.json")
        if path.name not in {MANIFEST.name, CATALOG.name}
        for data in [json.loads(path.read_text(encoding="utf-8"))]
        if isinstance(data, dict) and data.get("classification") == "platform-guidance"
        for guide in data.get("guides", [])
    }
    missing = sorted(set(screens) - set(PROFILES) - set(NOT_DRAFTED) - reviewed)
    if missing:
        raise SystemExit(f"Add a profile in sop_profiles.py (or NOT_DRAFTED) for: {', '.join(missing)}")

    titles = {route: s["title"] for route, s in screens.items()}
    used_by: dict[str, list[str]] = defaultdict(list)
    for route, profile in PROFILES.items():
        for prerequisite in profile.prerequisites:
            used_by[prerequisite.lower()].append(titles.get(route, route))

    guides: list[dict[str, Any]] = []
    review: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for route in sorted(PROFILES):
        if route in reviewed or route not in screens:
            continue
        screen, profile = screens[route], PROFILES[route]
        guide, notes = draft_guide(route, screen, profile, used_by.get(screen["title"].lower(), []))
        guides.append(guide)
        review[screen["module"]].append({"route": route, "title": screen["title"], "guide": guide,
                                         "profile": profile, "notes": notes})
    release = {"version": VERSION, "classification": "platform-guidance", "guides": guides}
    WorkflowRelease.model_validate(release)  # same checks the catalog applies when staging
    return release, review, sorted(reviewed)


def draft_guide(route: str, screen: dict[str, Any], profile: Profile,
                used_by: list[str]) -> tuple[dict[str, Any], list[str]]:
    title = screen["title"]
    notes: list[str] = []
    rules = screen.get("rules") or []
    required = required_fields(rules)
    fields = clean_fields(screen.get("fields") or [])
    actions = [str(a.get("label") if isinstance(a, dict) else a) for a in screen.get("actions") or []]
    if not rules:
        notes.append("No form rules were found in code; confirm the required fields.")
    if len(fields) < 3:
        notes.append("Few field labels were found; check the field list against the screen.")

    overview = [f"{title}: {profile.purpose}", f"Used by: {profile.users}."]
    if profile.prerequisites:
        overview.append("Before you start: " + "; ".join(profile.prerequisites) + " must be set up.")
    if used_by:
        overview.append("Records here are used in: " + ", ".join(sorted(set(used_by))[:6]) + ".")
    if profile.tip:
        overview.append("Tip: " + profile.tip)

    field_lines = []
    if fields:
        field_lines.append("Fields on the screen: " + ", ".join(fields[:18]) + ".")
    if rules:
        field_lines.append("Rules HIS checks before saving:")
        field_lines += [f"- {m}" for r in rules for m in r["messages"]][:16]
    if not field_lines:
        field_lines.append("Follow the labels on the screen; fields marked with a star are required.")

    error_lines = [f"- \"{m}\": {fix_for(m, (required_fields([{'messages': [m]}]) or [r['field']])[0])}."
                   for r in rules for m in r["messages"]][:10]
    error_lines += [
        ("- A screen or button is missing: your role does not have that right. Ask your HIS administrator to grant "
        "it in User Authorization."),
        ("- Save fails without a clear message: check your connection and try again; if it repeats, report it to IT "
        "with the time and screen name."),
    ]

    next_lines = []
    for p in PIPELINES:
        stage_routes = [s.route for s in p.stages]
        if route not in stage_routes:
            continue
        i = stage_routes.index(route)
        line = f"Part of the {p.title} process (step {i + 1} of {len(stage_routes)})."
        if i > 0:
            line += f" Before: {titles_for(p.stages[i - 1].route)}."
        if i + 1 < len(stage_routes):
            line += f" Next: {titles_for(p.stages[i + 1].route)} ({p.stages[i + 1].purpose.rstrip('.')})."
        next_lines.append(line)
    if not next_lines:
        next_lines.append("This screen is not part of a mapped end-to-end process yet."
                          + (" Its records are used in: " + ", ".join(sorted(set(used_by))[:6]) + "." if used_by
                             else ""))
        notes.append("Not in any process pipeline; tell us which process it belongs to, if any.")

    base = title.lower()
    keywords = [base, f"how to use {base}", f"{base} steps", f"{base} sop", f"{base} required fields",
                f"{base} error", f"{base} next step", route.replace("-", " ")]
    source = next((f for f in screen.get("component_files") or [] if SOURCE_PATTERN.match(f)
                   and f.endswith("index.tsx")), None) or next(
        (f for f in screen.get("component_files") or [] if SOURCE_PATTERN.match(f)), None)
    if source is None:
        source = screen["source_file"]
    guide = {
        "route": route,
        "language": "en",
        "owner": slug(screen["module"]),
        "overview": "overview",
        "source_file": source,
        "source_line": 1,
        "source_revision": git_blob_sha1(WORKSPACE / source),
        "sections": [
            {"id": "overview", "title": f"{title} · Purpose", "keywords": keywords[:6],
             "text": clip("\n".join(overview))},
            {"id": "steps", "title": f"{title} · Step by step", "keywords": [f"how to use {base}", f"{base} steps",
                                                                            f"{base} sop"],
             "text": clip(steps_text(title, profile.kind, required, actions))},
            {"id": "fields", "title": f"{title} · Fields and rules", "keywords": [f"{base} required fields",
                                                                                 f"{base} validation"],
             "text": clip("\n".join(field_lines))},
            {"id": "errors", "title": f"{title} · Common errors and fixes", "keywords": [f"{base} error",
                                                                                        f"why can't i save {base}"],
             "text": clip("\n".join(error_lines))},
            {"id": "next-steps", "title": f"{title} · Where it fits", "keywords": [f"{base} next step",
                                                                                   f"after {base}"],
             "text": clip("\n".join(next_lines))},
        ],
    }
    return guide, notes


_TITLE_CACHE: dict[str, str] = {}


def titles_for(route: str) -> str:
    if not _TITLE_CACHE:
        for s in json.loads(CATALOG.read_text(encoding="utf-8"))["screens"]:
            _TITLE_CACHE[s["route"]] = s["title"]
    return _TITLE_CACHE.get(route, route.replace("-", " ").title())


def write_review_docs(review: dict[str, list[dict[str, Any]]], reviewed: list[str]) -> None:
    REVIEW_DIR.mkdir(parents=True, exist_ok=True)
    index = [
        "# HIS screen SOP drafts — for module owner review",
        "",
        (f"Release `{VERSION}` in `HIS_AI_Agent/fixtures/native/sop-drafts.json`. **Not published.** The AI agent "
        "uses these only after a reviewer approves the release (see `HIS_AI_Agent/scripts/draft_sops.py`)."),
        "",
        ("Facts (fields, rules, buttons, process steps) come from the code. The purpose, users, prerequisites and tip "
        "lines are drafts written from screen names and code; please check them first."),
        "",
        ("**How to review:** read your module's file, tick each screen, and send corrections (or edit "
        "`HIS_AI_Agent/scripts/sop_profiles.py`). Then regenerate, stage and publish with a review record."),
        "",
        "| Module | Screens | File |",
        "| --- | --- | --- |",
    ]
    for module in sorted(review):
        name = f"{slug(module)}.md"
        index.append(f"| {module} | {len(review[module])} | [{name}]({name}) |")
        lines = [f"# {module} — SOP drafts", "", (f"Owner label: `{slug(module)}` · {len(review[module])} screens · "
                 "status: **draft, needs review**"), ""]
        for item in review[module]:
            lines += [f"## {item['title']} (`/{item['route']}`)", "",
                      "- [ ] Purpose, users and prerequisites are correct",
                      "- [ ] Steps match how staff really use the screen",
                      "- [ ] Rules and error fixes are correct",
                      "- [ ] Process position (before / next) is correct", ""]
            for note in item["notes"]:
                lines.append(f"> Check: {note}")
            if item["notes"]:
                lines.append("")
            lines.append(f"_Source: `{item['guide']['source_file']}` · revision "
                         f"`{item['guide']['source_revision'][:12]}`_")
            lines.append("")
            for section in item["guide"]["sections"]:
                lines += [f"### {section['title'].split(' · ', 1)[-1]}", "", section["text"], ""]
        (REVIEW_DIR / name).write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8", newline="\n")
    index += ["", "## Screens with an existing reviewed guide (not redrafted)", "",
              ", ".join(f"`{r}`" for r in reviewed), "", "## Screens with no SOP drafted (owner decision needed)",
              ""]
    index += [f"- `{route}`: {reason}" for route, reason in sorted(NOT_DRAFTED.items())]
    (REVIEW_DIR / "README.md").write_text("\n".join(index).rstrip() + "\n", encoding="utf-8", newline="\n")


def main() -> None:
    release, review, reviewed = build()
    MANIFEST.write_text(json.dumps(release, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    write_review_docs(review, reviewed)
    print(f"Drafted {len(release['guides'])} SOPs in {len(review)} modules -> {MANIFEST.name}, {REVIEW_DIR}")


if __name__ == "__main__":
    main()
