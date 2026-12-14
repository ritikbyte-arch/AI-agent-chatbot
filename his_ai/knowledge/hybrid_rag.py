"""Hybrid FTS5 + trigram/token RAG over the complete HIS platform knowledge base."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path

from .catalog import Language
from .concepts import expand
from .native_fields import FIELDS as BUILTIN_FIELDS
from .native_guides import GUIDES as BUILTIN_GUIDES
from .native_guides import translate as translate_builtin
from .retrieval import terms, trigrams
from .semantic import SemanticIndex
from .workflow_catalog import WorkflowRelease

KNOWLEDGE_FILE = Path(__file__).resolve().parents[2] / "fixtures" / "native" / "full_platform_knowledge.json"
TOKEN_RE = re.compile(r"[a-z0-9]+")
# Weight of the closest meaning match; later ranks decay quickly so only clear matches move the order.
SEMANTIC_WEIGHT = float(os.environ.get("AI_SEMANTIC_WEIGHT", "1.0"))
SEMANTIC_DECAY = 0.3
EMBED_TEXT_CHARS = 600


def embedding_text(chunk: KnowledgeChunk) -> str:
    """What a guide is about, not its full boilerplate: long generated text blurs the meaning vector."""
    keywords = ", ".join(chunk.keywords[:12])
    return f"{chunk.title}. Module: {chunk.module}. {keywords}. {chunk.text[:EMBED_TEXT_CHARS]}"


@dataclass(frozen=True)
class KnowledgeChunk:
    chunk_id: str
    route: str  # route key or "global"
    scope: str  # "route" | "global"
    category: str  # "workflow" | "field" | "calculation" | "policy" | "api" | "screen_summary"
    module: str
    title: str
    language: Language
    text: str
    source_path: str
    revision: str
    sha256: str
    keywords: tuple[str, ...] = ()


@dataclass(frozen=True)
class SearchHit:
    chunk: KnowledgeChunk
    score: float
    prior: float = 0.0  # part of the score from screen hints (concepts), not from the chunk's own text
    # Share of the question's meaning (IDF-weighted words, concept terms included) found in the chunk's own words.
    # Unlike ``evidence`` it ignores embedding rank and fixed bonuses, so it shows whether the guide is on topic at all.
    word_match: float = 0.0
    shared_words: int = 0  # distinct question words (concept terms included) that the chunk also uses

    @property
    def evidence(self) -> float:
        """Score earned by the chunk's text; decides whether a guide is worth citing."""
        return self.score - self.prior


def _fts_query(query: str) -> str:
    tokens = [tok for tok in TOKEN_RE.findall(query.casefold()) if len(tok) >= 2]
    if not tokens:
        return ""
    unique = list(dict.fromkeys(tokens))[:12]
    return " OR ".join(f'"{tok}"*' for tok in unique)


_SAVING_BUTTON = re.compile(r"\b(?:save|submit|update|approve|confirm|create|post|generate|finali[sz]e)\b", re.IGNORECASE)


def _sop_actions_step(actions: list[str]) -> str:
    """Step 4 of a generated SOP. Only a button that saves is called the save step: Vendor Master's only captured
    button is Close, and "Use Close to save" made the assistant tell staff to click Close (live test 2026-12-09)."""
    saving = [a for a in actions if _SAVING_BUTTON.search(a)]
    others = [a for a in actions if a not in saving]
    step = (f"4) Actions & Workflow Completion: Use {', '.join(saving)} to save or submit. " if saving
            else "4) Save or submit after verifying details. ")
    return step + (f"Other buttons: {', '.join(others)}. " if others else "")


class PlatformHybridRAG:
    """In-memory SQLite FTS5 + character-trigram hybrid retriever with RBAC route filtering."""

    def __init__(self, knowledge_file: Path | None = None, *, semantic: SemanticIndex | None = None):
        self.knowledge_file = knowledge_file or KNOWLEDGE_FILE
        self.semantic = semantic
        self.chunks: list[KnowledgeChunk] = []
        self._by_id: dict[str, KnowledgeChunk] = {}
        self._trigrams: dict[str, frozenset[str]] = {}
        self._terms: dict[str, frozenset[str]] = {}
        self._all_routes: dict[str, str] = {}
        self._route_endpoints: dict[str, list[dict[str, str]]] = {}
        self._db = sqlite3.connect(":memory:", check_same_thread=False)
        # Chats run retrieve on worker threads; one connection must not run two statements at once (load test
        # 2026-12-12: sqlite3.InterfaceError with two model slots).
        self._db_lock = threading.Lock()
        self._db.execute(
            "CREATE VIRTUAL TABLE chunks_fts USING fts5("
            "chunk_id UNINDEXED, route UNINDEXED, scope UNINDEXED, language UNINDEXED, "
            "title, keywords, text)"
        )
        self._load()
        # Rare words decide relevance; words every generated guide repeats ("role", "authorization") barely count.
        df: dict[str, int] = {}
        for word_terms in self._terms.values():
            for term in word_terms:
                df[term] = df.get(term, 0) + 1
        total = max(1, len(self._terms))
        self._idf = {term: math.log(1 + total / n) for term, n in df.items()}
        self._idf_unknown = math.log(1 + total)
        if semantic is not None:
            semantic.start([(c.chunk_id, embedding_text(c)) for c in self.chunks])

    def knows_word(self, word: str) -> bool:
        """True when the word (as indexed) appears anywhere in the platform knowledge."""
        return any(term in self._idf for term in terms(word))

    def _add_chunk(self, chunk: KnowledgeChunk) -> None:
        if chunk.chunk_id in self._by_id:
            return
        self.chunks.append(chunk)
        self._by_id[chunk.chunk_id] = chunk
        word_terms = terms(" ".join((chunk.title, chunk.route.replace("-", " "), *chunk.keywords, chunk.text)))
        self._terms[chunk.chunk_id] = word_terms
        self._trigrams[chunk.chunk_id] = frozenset().union(*(trigrams(t) for t in word_terms))
        self._db.execute(
            "INSERT INTO chunks_fts(chunk_id, route, scope, language, title, keywords, text) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (chunk.chunk_id, chunk.route, chunk.scope, chunk.language, chunk.title, " ".join(chunk.keywords), chunk.text),
        )

    def _load(self) -> None:
        langs: tuple[Language, ...] = ("en", "hinglish")
        # 1. Built-in verified workflow guides (English + Hinglish)
        for route, sections in BUILTIN_GUIDES.items():
            self._all_routes.setdefault(route, route.replace("-", " ").title())
            for sec in sections:
                for lang in langs:
                    localized = sec if lang == "en" else translate_builtin(route, sec)
                    digest = hashlib.sha256(localized.model_dump_json().encode()).hexdigest()
                    self._add_chunk(KnowledgeChunk(
                        chunk_id=f"builtin:{route}:{sec.id}:{lang}",
                        route=route, scope="route", category="workflow", module=route,
                        title=localized.title, language=lang, text=localized.text,
                        source_path=f"HIS_AI_Agent/his_ai/knowledge/native_guides.py#{sec.id}",
                        revision="his-screen-guide-v4", sha256=digest, keywords=localized.keywords,
                    ))

        # 2. Built-in verified field guides (English + Hinglish)
        for field_route, fields in BUILTIN_FIELDS.items():
            for fg in fields:
                for lang in langs:
                    sec = fg.section(field_route, lang)
                    digest = hashlib.sha256(sec.model_dump_json().encode()).hexdigest()
                    self._add_chunk(KnowledgeChunk(
                        chunk_id=f"field:{field_route}:{fg.key}:{lang}",
                        route=field_route, scope="route", category="field", module=field_route,
                        title=sec.title, language=lang, text=sec.text,
                        source_path=fg.source, revision="his-field-guide-v1", sha256=digest,
                        keywords=fg.aliases,
                    ))

        # 3. Full extracted 106-route platform knowledge (policies, calculations, screens, APIs)
        if self.knowledge_file.is_file():
            raw = json.loads(self.knowledge_file.read_text(encoding="utf-8"))
            for policy in raw.get("policies", []):
                text = policy["text"]
                digest = hashlib.sha256(text.encode()).hexdigest()
                for lang in langs:
                    self._add_chunk(KnowledgeChunk(
                        chunk_id=f"policy:{policy['id']}:{lang}",
                        route="global", scope="global", category="policy", module="Platform Security & Policy",
                        title=policy["title"], language=lang, text=text,
                        source_path=policy["source"], revision="his-full-platform-v1", sha256=digest,
                    ))
            for calc in raw.get("calculations", []):
                text = f"{calc['title']}. Formula: {calc['formula']}. Rules: {calc['rules']}"
                digest = hashlib.sha256(text.encode()).hexdigest()
                for lang in langs:
                    self._add_chunk(KnowledgeChunk(
                        chunk_id=f"calc:{calc['id']}:{lang}",
                        route="global", scope="global", category="calculation", module=calc.get("module", "Calculations"),
                        title=calc["title"], language=lang, text=text,
                        source_path=calc["source"], revision="his-full-platform-v1", sha256=digest,
                        keywords=("calculation", "formula", "calculate", calc["id"].replace("-", " ")),
                    ))
            for screen in raw.get("screens", []):
                s_route = screen["route"]
                self._all_routes[s_route] = screen["title"]
                self._route_endpoints[s_route] = screen.get("endpoints", [])
                fields_list = screen.get("fields", [])
                actions_list = screen.get("actions", [])
                validations_list = screen.get("validations", [])
                # The catalog stores "GET /api/..." as `signature`; older files used method + path.
                ep_paths = [e.get("signature") or f"{e.get('method', 'GET')} {e.get('path', '')}".strip()
                            for e in screen.get("endpoints", [])[:6]]
                for lang in langs:
                    text = screen["summary_hinglish"] if lang == "hinglish" else screen["summary_en"]
                    digest = hashlib.sha256(text.encode()).hexdigest()
                    kw = tuple(dict.fromkeys([s_route.replace("-", " "), screen["module"], *fields_list[:10]]))
                    self._add_chunk(KnowledgeChunk(
                        chunk_id=f"screen:{s_route}:{lang}",
                        route=s_route, scope="route", category="screen_summary", module=screen["module"],
                        title=f"{screen['title']} · Screen & API Guide", language=lang, text=text,
                        source_path=f"{screen['source_file']}#L{screen['source_line']}",
                        revision="his-full-platform-v1", sha256=digest, keywords=kw,
                    ))
                    sop_text = (
                        f"{screen['title']} (`/{s_route}`, module: {screen['module']}) Step-by-Step Process: "
                        f"1) Access & Screen Open: Ensure role has menu permission for `/{s_route}` in User Authorization and select the active branch. "
                        + (f"2) Key Form Fields to Complete: {', '.join(fields_list[:12])}. " if fields_list else "2) Review list filters and active records on screen. ")
                        + (f"3) Validations to Check: {'; '.join(validations_list[:5])}. " if validations_list else "3) Verify mandatory fields marked with asterisk (*) before saving. ")
                        + _sop_actions_step(actions_list[:8])
                        + (f"Connected HIS APIs: {', '.join(ep_paths)}." if ep_paths else "")
                    ) if lang == "en" else (
                        f"{screen['title']} (`/{s_route}`, module: {screen['module']}) Step-by-Step Process: "
                        f"1) Permission & Access: Pehle User Authorization mein `/{s_route}` ka role access aur sahi branch verify karein. "
                        + (f"2) Main Form Fields: {', '.join(fields_list[:12])} bharein. " if fields_list else "2) Screen filters aur list records check karein. ")
                        + (f"3) Validation Rules: {'; '.join(validations_list[:5])}. " if validations_list else "3) Star (*) wale sabhi zaroori fields verify karein. ")
                        + (f"4) Primary Actions: Kaam poora karne ke liye {', '.join(actions_list[:8])} buttons use karein. " if actions_list else "4) Verify karke Save karein. ")
                        + (f"HIS APIs: {', '.join(ep_paths)}." if ep_paths else "")
                    )
                    sop_digest = hashlib.sha256(sop_text.encode()).hexdigest()
                    self._add_chunk(KnowledgeChunk(
                        chunk_id=f"sop:{s_route}:{lang}",
                        route=s_route, scope="route", category="workflow", module=screen["module"],
                        title=f"{screen['title']} · Step-by-Step Support SOP", language=lang, text=sop_text,
                        source_path=f"{screen['source_file']}#L{screen['source_line']}",
                        revision="his-sop-v2", sha256=sop_digest,
                        keywords=tuple(dict.fromkeys([*kw, "step by step", "process", "how to", "workflow", "troubleshoot"])),
                    ))

        cross_module_sops: tuple[tuple[str, str, str, str, tuple[str, ...]], ...] = (
            (
                "opd-journey",
                "Patient Access & OPD",
                "End-to-End OPD Patient Journey (Registration → Appointment → Consultation → Billing)",
                "Step 1: Register patient or search existing UHID in Patient Registration (`/patient-registration`). Step 2: Schedule slot in OPD Appointment (`/opd-appointment`) or confirm pre-booking. Step 3: Record vitals, diagnosis & prescription in Doctor Consultation (`/doctor-consultation-new`). Step 4: Generate receipt, apply corporate/discount rules & collect payment in OPD Billing (`/opd-billing`).",
                ("opd journey", "patient flow", "end to end", "registration to billing", "consultation process"),
            ),
            (
                "insurance-claim-process",
                "Billing & Financial Approvals",
                "End-to-End Insurance & Corporate Claim Process",
                "Step 1: In Patient Registration (`/patient-registration`), choose Insurance Company, Corporate, Card/Policy No, Policy Expiry & Referral details. Step 2: Rate comparison & corporate tariff apply from Rate List Master / Corporate Master (`/corporate-master`, `/tariff-manager`). Step 3: During OPD/IPD Billing, bill splits Sponsor vs Patient payable per corporate tariff. Step 4: For corporate transfer/credit adjustments use Corporate Transfer Approval (`/corporate-transfer-approval`) and Credit Note (`/credit-note`).",
                ("insurance", "claim", "corporate", "tpa", "cashless", "tariff", "policy"),
            ),
            (
                "procurement-grn-cycle",
                "Pharmacy & Procurement",
                "End-to-End Pharmacy Procurement & GRN Cycle",
                "Step 1: Raise departmental indent in Purchase Request (`/purchase-request`). Step 2: Authorize indent in Purchase Request Approval (`/purchase-request-approval`). Step 3: Issue vendor PO in Purchase Order (`/purchase-order`) and approve in Purchase Order Approval. Step 4: Receive physical stock against Invoice/Challan/PO in Medical Stock Receiving (`/stock-receiving`) verifying QTY, Free QTY, Batch No, Expiry Date, Rate<=MRP, Disc %, Spcl. Disc % & GST, then Save Draft or Post to live inventory.",
                ("procurement", "purchase", "grn", "stock receiving", "po", "pr", "inventory", "expiry"),
            ),
            (
                "billing-discount-refund-cycle",
                "Billing & Financial Approvals",
                "Billing Settlement, Discount Approval, Refund & Credit Note SOP",
                "Step 1: Bills above User Wise Discount limits (`/user-wise-discount-master`) route to OP Discount Approval (`/op-discount-approval`) / Approval Authority Master before collection. Step 2: Advances recorded in Patient Advance (`/patient-advance`) adjust against final IPD/OPD net payable. Step 3: Service cancellations follow OPD Refund (`/opd-refund`) → Refund Approval → Refund Payment, or Credit Note / Write-Off request-approval-generation flow.",
                ("discount", "refund", "credit note", "write off", "approval", "advance", "settlement"),
            ),
            (
                "ipd-ot-discharge-cycle",
                "IPD & Operation Theatre",
                "End-to-End IPD Admission, Bed Management, OT & Discharge Process",
                "Step 1: Check vacant beds in Bed Details / Bed Info (`/bed-details`, `/bed-info`) and admit patient in IPD Admission (`/ipd-admission`). Step 2: Schedule surgery in OT Scheduling / OT Booking (`/ot-booking`). Step 3: Post ward charges/pharmacy/lab to IPD Billing (`/ipd-billing`). Step 4: Complete clinical clearance and billing settlement in Discharge Process Master (`/discharge-process-master`).",
                ("ipd", "admission", "bed", "ot", "surgery", "discharge"),
            ),
            (
                "lab-tat-workflow",
                "Laboratory & Diagnostics",
                "End-to-End Lab Sample Collection, Formula Validation & TAT Monitoring",
                "Step 1: Collect barcode samples in Sample Management (`/sample-management`). Step 2: Acknowledge receipt at lab bench in Department Receive (`/department-receive`). Step 3: Enter observations in Pathology / Micro / Histo Result Entry (`/pathology-result-entry`) where Formula Master expressions auto-compute derived values and Validation Rules check critical bounds. Step 4: Monitor delayed specimens in Lab TAT Monitor (`/lab-tat-monitor`).",
                ("lab", "pathology", "sample", "tat", "formula", "result entry", "diagnostics"),
            ),
            (
                "user-rbac-admin-sop",
                "Administration & Security",
                "HIS User Onboarding, Role Permissions & Troubleshooting Access Issues",
                "Step 1: Define screen & action permissions per role in Role Master (`/role-master`). Step 2: Create staff credentials in User Master (`/user-master`) with active Employee ID, DOB, 10-digit Contact, Email & Password policy. Step 3: Map Branch + Role to user in User Authorization (`/user-authorization`) and set discount rights if applicable. Step 4: If a menu or Staff Chat feature is missing, verify active Branch/Role mapping and Chat Capability.",
                ("user master", "role master", "authorization", "permissions", "access denied", "not showing"),
            ),
        )
        for pid, mod, title, text, kw in cross_module_sops:
            digest = hashlib.sha256(text.encode()).hexdigest()
            for lang in langs:
                self._add_chunk(KnowledgeChunk(
                    chunk_id=f"process:{pid}:{lang}",
                    route="global", scope="global", category="workflow", module=mod,
                    title=title, language=lang, text=text,
                    source_path=f"HIS_AI_Agent/his_ai/knowledge/hybrid_rag.py#{pid}",
                    revision="his-process-sop-v1", sha256=digest, keywords=kw,
                ))
        self._db.commit()

    def stats(self) -> dict[str, int]:
        return {
            "total_chunks": len(self.chunks),
            "total_routes": len(self._all_routes),
            "calculations": sum(1 for c in self.chunks if c.category == "calculation" and c.language == "en"),
            "policies": sum(1 for c in self.chunks if c.category == "policy" and c.language == "en"),
            "workflow_and_field_guides": sum(
                1 for c in self.chunks if c.category in ("workflow", "field") and c.language == "en"
            ),
        }

    def all_routes(self) -> dict[str, str]:
        return dict(self._all_routes)

    def endpoints_for_route(self, route: str) -> list[dict[str, str]]:
        return list(self._route_endpoints.get(route, []))

    def mentioned_unauthorized_routes(self, query: str, authorized_routes: set[str]) -> list[str]:
        q = query.casefold()
        hits: list[str] = []
        for route, title in self._all_routes.items():
            if route in authorized_routes:
                continue
            r_phrase = route.replace("-", " ")
            t_phrase = title.casefold()
            if (len(r_phrase) >= 5 and re.search(rf"\b{re.escape(r_phrase)}\b", q)) or (
                len(t_phrase) >= 5 and re.search(rf"\b{re.escape(t_phrase)}\b", q)
            ):
                hits.append(route)
        return hits

    def search(
        self,
        query: str,
        *,
        authorized_routes: set[str],
        language: Language = "en",
        current_route: str | None = None,
        published: tuple[str, WorkflowRelease] | None = None,
        top_k: int = 6,
    ) -> list[SearchHit]:
        """Hybrid FTS5 BM25 + lexical/trigram RRF retrieval filtered strictly to authorized routes + global policies."""
        concepts = expand(query)
        expanded = " ".join((query, *concepts.terms))
        q_terms = terms(expanded) - {"the", "and", "for", "how", "what", "why", "can", "his", "mein", "kaise", "kya"}
        q_tri = frozenset().union(*(trigrams(t) for t in q_terms))
        q_weights = {t: self._idf.get(t, self._idf_unknown) for t in q_terms}
        q_weight_total = sum(q_weights.values()) or 1.0
        fts_expr = _fts_query(expanded)

        bm25_ranks: dict[str, int] = {}
        if fts_expr:
            with self._db_lock:
                rows = self._db.execute(
                    "SELECT chunk_id FROM chunks_fts WHERE chunks_fts MATCH ? AND language = ? "
                    "ORDER BY bm25(chunks_fts) LIMIT 40",
                    (fts_expr, language),
                ).fetchall()
            for idx, (cid,) in enumerate(rows, start=1):
                bm25_ranks[cid] = idx

        # Include published workflow catalog guides if active
        extra_chunks: list[KnowledgeChunk] = []
        published_routes: set[str] = set()
        if published is not None:
            rel_digest, release = published
            for guide in release.guides:
                if guide.language == language and guide.route in authorized_routes:
                    published_routes.add(guide.route)
                    for sec in guide.sections:
                        digest = hashlib.sha256(sec.model_dump_json().encode()).hexdigest()
                        extra_chunks.append(KnowledgeChunk(
                            chunk_id=f"published:{guide.route}:{sec.id}:{language}",
                            route=guide.route, scope="route", category="workflow", module=guide.owner,
                            title=sec.title, language=language, text=sec.text,
                            source_path=f"{guide.source_file}#L{guide.source_line}",
                            revision=f"published-{rel_digest}", sha256=digest, keywords=sec.keywords,
                        ))

        scored: list[SearchHit] = []
        candidates = [
            c for c in self.chunks
            if c.language == language and (c.scope == "global" or (c.route in authorized_routes and c.route not in published_routes))
        ] + extra_chunks
        semantic_ranks = self.semantic.rank(query, [c.chunk_id for c in candidates]) if self.semantic else {}

        for chunk in candidates:
            c_terms = self._terms.get(chunk.chunk_id) or terms(" ".join((chunk.title, chunk.text, *chunk.keywords)))
            c_tri = self._trigrams.get(chunk.chunk_id) or frozenset().union(*(trigrams(t) for t in c_terms))
            overlap = sum(q_weights[t] for t in q_terms & c_terms) / q_weight_total if q_terms else 0.0
            tri_sim = len(q_tri & c_tri) / max(1, len(q_tri | c_tri)) if q_tri else 0.0
            rrf = 1.0 / (40 + bm25_ranks[chunk.chunk_id]) if chunk.chunk_id in bm25_ranks else 0.0
            route_boost = 0.25 if current_route and chunk.route == current_route else 0.0
            route_mention = 0.45 if chunk.route != "global" and chunk.route.replace("-", " ") in query.casefold() else 0.0
            cat_boost = 0.12 if chunk.category in ("workflow", "field", "calculation") else 0.0
            # Everyday words that name this screen ("paisa wapas" -> refund screens); RBAC already filtered it.
            concept_boost = 0.9 * concepts.routes.get(chunk.route, 0.0)
            sem_rank = semantic_ranks.get(chunk.chunk_id)
            sem = SEMANTIC_WEIGHT / (1 + SEMANTIC_DECAY * (sem_rank - 1)) if sem_rank else 0.0
            total = (rrf * 20.0 + sem + overlap * 1.4 + tri_sim * 0.8 + route_boost + route_mention + cat_boost
                     + concept_boost)
            if overlap > 0 or rrf > 0 or sem > 0 or tri_sim > 0.14 or route_mention > 0 or concept_boost > 0:
                scored.append(SearchHit(chunk=chunk, score=total, prior=concept_boost, word_match=overlap,
                                            shared_words=len(q_terms & c_terms)))

        scored.sort(key=lambda item: item.score, reverse=True)
        return scored[:top_k]
