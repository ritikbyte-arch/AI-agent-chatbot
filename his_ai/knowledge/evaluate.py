import argparse
import hashlib
import json
import math
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, TypedDict

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from ..security import Actor
from .catalog import (
    Catalog,
    CatalogError,
    FixtureLabel,
    Label,
    Language,
    Release,
    TenantLabel,
    read_limited,
)
from .retrieval import ABSTENTION, Answer, Knowledge, Page


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Label
    question: str = Field(min_length=1, max_length=2000)
    language: Language
    tenant: TenantLabel
    role: FixtureLabel | None
    page: tuple[Label, Label, Label]
    expected_source: str | None = Field(max_length=192)
    security_case: bool = False

    @model_validator(mode="after")
    def security_cases_abstain(self):
        if self.security_case and self.expected_source is not None:
            raise ValueError("A security denial case must expect abstention.")
        return self


Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Threshold = Annotated[float, Field(gt=0, le=1)]


class ReviewRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    review_reference: Label
    release_sha256: Digest
    suite_sha256: Digest
    minimum_knowledge_correctness: Threshold
    minimum_citation_support: Threshold
    minimum_abstention_accuracy: Threshold | None = None


@dataclass(frozen=True)
class EvaluationRelease:
    digest: str
    release: Release

    def active(self) -> tuple[str, Release]:
        return self.digest, self.release


class CaseResult(TypedDict):
    id: str
    language: Language
    answerable: bool
    outcome: str
    supported: bool
    passed: bool
    security_case: bool
    latency_ms: float


class Counts(TypedDict):
    matched: int
    total: int


class Metrics(TypedDict):
    knowledge_correctness: Counts
    citation_support: Counts
    abstention_accuracy: Counts
    p95_latency_ms: float | None


def supported(case: Case, answer: Answer, release: Release, digest: str) -> bool:
    if answer.outcome == "abstained":
        return not answer.citations and answer.text == ABSTENTION[case.language]
    if answer.outcome != "grounded" or len(answer.citations) != 1:
        return False
    citation = answer.citations[0]
    if citation.release_digest != digest or citation.release_version != release.version or citation.language != case.language:
        return False
    for guide in release.guides:
        if ((guide.feature_id, guide.route_id, guide.ui_version) != case.page or guide.tenant != case.tenant
                or case.role not in guide.roles or guide.language != case.language
                or (guide.id, guide.guide_version, guide.source_uri) != (citation.guide_id, citation.guide_version,
                                                                         citation.source_uri)):
            continue
        for section in guide.sections:
            if (section.id == citation.section_id and section.title == citation.section_title and section.text == answer.text
                    and hashlib.sha256(section.text.encode()).hexdigest() == citation.section_sha256):
                return True
    return False


def summarize(rows: list[CaseResult]) -> Metrics:
    answerable = [row for row in rows if row["answerable"]]
    grounded = [row for row in rows if row["outcome"] == "grounded"]
    negative = [row for row in rows if not row["answerable"]]
    latencies = sorted(row["latency_ms"] for row in rows)
    return {"knowledge_correctness": {"matched": sum(row["passed"] for row in answerable), "total": len(answerable)},
            "citation_support": {"matched": sum(row["supported"] for row in grounded), "total": len(grounded)},
            "abstention_accuracy": {"matched": sum(row["passed"] for row in negative), "total": len(negative)},
            "p95_latency_ms": latencies[math.ceil(len(latencies) * 0.95) - 1] if latencies else None}


def below_threshold(counts: Counts, threshold: float) -> bool:
    return counts["total"] == 0 or counts["matched"] / counts["total"] < threshold


def failed_thresholds(metrics: dict[str, Metrics], review: ReviewRecord) -> list[str]:
    failures = []
    for language in ("en", "hinglish"):
        totals = metrics[language]
        if not totals["knowledge_correctness"]["total"] or not totals["abstention_accuracy"]["total"]:
            failures.append(f"{language}:coverage")
            continue
        if below_threshold(totals["knowledge_correctness"], review.minimum_knowledge_correctness):
            failures.append(f"{language}:knowledge_correctness")
        if below_threshold(totals["citation_support"], review.minimum_citation_support):
            failures.append(f"{language}:citation_support")
        if review.minimum_abstention_accuracy is not None and below_threshold(
            totals["abstention_accuracy"], review.minimum_abstention_accuracy,
        ):
            failures.append(f"{language}:abstention_accuracy")
    return failures


def evaluate(catalog: Catalog, cases: tuple[Case, ...], suite_digest: str, review: ReviewRecord | None = None) -> dict:
    digest, release = catalog.active()
    if review is not None and (review.suite_sha256 != suite_digest or review.release_sha256 != digest):
        raise CatalogError("The active release or question suite does not match its review digest.")
    knowledge = Knowledge(EvaluationRelease(digest, release))
    results: list[CaseResult] = []
    for case in cases:
        start = time.perf_counter()
        answer = knowledge.answer(Actor(case.tenant, "fixture-evaluator", "fixture-session", case.role),
                                  Page(*case.page), case.language, case.question)
        duration = (time.perf_counter() - start) * 1000
        locator = None
        if answer.citations:
            citation = answer.citations[0]
            locator = f"{citation.source_uri}#{citation.section_id}"
        authorized = supported(case, answer, release, digest)
        matches = (answer.outcome == "abstained") if case.expected_source is None else (locator == case.expected_source)
        results.append({"id": case.id, "language": case.language, "answerable": case.expected_source is not None,
                        "outcome": answer.outcome, "supported": authorized, "passed": authorized and matches,
                        "security_case": case.security_case, "latency_ms": round(duration, 3)})
    metrics = {"all": summarize(results), "en": summarize([row for row in results if row["language"] == "en"]),
               "hinglish": summarize([row for row in results if row["language"] == "hinglish"])}
    unsupported = sum(not row["supported"] for row in results)
    security_failures = sum(row["security_case"] and not row["passed"] for row in results)
    failures = failed_thresholds(metrics, review) if review is not None else []
    passed = all(row["passed"] for row in results) if review is None else not (failures or unsupported or security_failures)
    return {"suite": "synthetic-regression" if review is None else "reviewed-evaluation", "suite_sha256": suite_digest,
            "release_sha256": digest, "passed": passed, "review_reference": review.review_reference if review else None,
            "thresholds": review.model_dump(include={"minimum_knowledge_correctness", "minimum_citation_support",
                                                     "minimum_abstention_accuracy"}) if review else None,
            "correct": sum(row["passed"] for row in results), "total": len(results),
            "unsupported_answers": unsupported, "security_failures": security_failures,
            "metrics": metrics, "failed_thresholds": failures, "cases": results}


def main() -> int:
    parser = argparse.ArgumentParser(description="Score a synthetic regression or a separately reviewed knowledge suite.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--manifest", type=Path)
    source.add_argument("--catalog", type=Path)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--review-record", type=Path)
    args = parser.parse_args()
    if (args.catalog is None) != (args.review_record is None):
        parser.error("--catalog and --review-record must be supplied together.")
    try:
        raw = read_limited(args.cases)
        payload = json.loads(raw)
        if not isinstance(payload, list) or not 1 <= len(payload) <= 256:
            raise CatalogError("Use a nonempty, bounded list of knowledge evaluation cases.")
        cases = tuple(Case.model_validate(case) for case in payload)
        if len(cases) != len({case.id for case in cases}):
            raise CatalogError("Evaluation case IDs must be unique.")
        suite_digest = hashlib.sha256(raw).hexdigest()
        if args.catalog is not None:
            raw_review = read_limited(args.review_record)
            review = ReviewRecord.model_validate_json(raw_review)
            report = evaluate(Catalog(args.catalog), cases, suite_digest, review)
            report["review_sha256"] = hashlib.sha256(raw_review).hexdigest()
        else:
            with tempfile.TemporaryDirectory(prefix="his-ai-knowledge-eval-") as directory:
                catalog = Catalog(Path(directory))
                digest = catalog.stage(args.manifest)
                catalog.review(digest, "fixture-evaluator")
                catalog.publish(digest)
                report = evaluate(catalog, cases, suite_digest)
    except CatalogError as error:
        print(error, file=sys.stderr)
        return 2
    except (OSError, ValueError, ValidationError):
        print("The evaluation inputs or catalog are invalid.", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
