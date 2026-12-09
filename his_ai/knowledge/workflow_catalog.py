"""Publish reviewed, immutable platform guidance for the native workspace."""

import argparse
import hashlib
import sys
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from .catalog import (
    DIGEST,
    MAX_RELEASE_BYTES,
    CatalogError,
    Label,
    Language,
    ScreenRoute,
    Section,
    read_limited,
    write_atomic,
)

MAX_GUIDES = 512


class WorkflowGuide(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    route: ScreenRoute
    language: Language
    owner: Label
    overview: Label
    source_file: Annotated[str, StringConstraints(
        pattern=r"^HIS_Frontend/src/(?:[a-zA-Z0-9_-]+/)+[a-zA-Z0-9_.-]+\.tsx?$", max_length=180,
    )]
    source_line: Annotated[int, Field(strict=True, ge=1, le=100_000)]
    source_revision: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{40}$")]
    sections: tuple[Section, ...] = Field(min_length=1, max_length=16)

    @model_validator(mode="after")
    def validate_sections(self):
        ids = {section.id for section in self.sections}
        if self.overview not in ids or len(ids) != len(self.sections):
            raise ValueError("A guide needs unique section IDs and a valid overview.")
        return self


class WorkflowRelease(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    version: Label
    classification: Literal["platform-guidance"]
    guides: tuple[WorkflowGuide, ...] = Field(min_length=1, max_length=MAX_GUIDES)

    @model_validator(mode="after")
    def validate_guides(self):
        if len(self.guides) != len({(guide.route, guide.language) for guide in self.guides}):
            raise ValueError("A release can contain one guide per route and language.")
        return self


class WorkflowReview(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    release_sha256: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
    reviewer: Label
    review_reference: Label


class WorkflowCatalog:
    def __init__(self, root: Path):
        self.root = root

    def stage(self, source: Path, *additional_sources: Path, version: str | None = None) -> str:
        if additional_sources and version is None:
            raise CatalogError("A combined platform workflow release requires a version.")
        try:
            release = WorkflowRelease.model_validate_json(read_limited(source).decode("utf-8-sig"))
            if version is not None:
                guides = list(release.guides)
                for path in additional_sources:
                    module = WorkflowRelease.model_validate_json(read_limited(path).decode("utf-8-sig"))
                    guides.extend(module.guides)
                    if len(guides) > MAX_GUIDES:
                        raise CatalogError(f"A platform workflow release can contain at most {MAX_GUIDES} guides.")
                release = WorkflowRelease(version=version, classification="platform-guidance",
                                          guides=tuple(sorted(guides, key=lambda guide: (guide.route, guide.language))))
        except (OSError, UnicodeError, ValidationError) as error:
            raise CatalogError("Invalid platform workflow release.") from error
        contents = release.model_dump_json().encode()
        if len(contents) > MAX_RELEASE_BYTES:
            raise CatalogError("Normalized platform workflow release exceeds its size limit.")
        digest = hashlib.sha256(contents).hexdigest()
        write_atomic(self.root / "releases" / f"{digest}.json", contents)
        return digest

    def _release(self, digest: str) -> WorkflowRelease:
        if DIGEST.fullmatch(digest) is None:
            raise CatalogError("Expected a platform workflow release digest.")
        try:
            contents = read_limited(self.root / "releases" / f"{digest}.json")
            if hashlib.sha256(contents).hexdigest() != digest:
                raise CatalogError("Platform workflow release failed its integrity check.")
            return WorkflowRelease.model_validate_json(contents)
        except (OSError, ValidationError) as error:
            raise CatalogError("The staged platform workflow release is unavailable.") from error

    def _review(self, digest: str, source: Path) -> WorkflowReview:
        try:
            review = WorkflowReview.model_validate_json(read_limited(source, 1024).decode("utf-8-sig"))
        except (OSError, UnicodeError, ValidationError) as error:
            raise CatalogError("The platform workflow release requires a review record.") from error
        if review.release_sha256 != digest:
            raise CatalogError("The review record is for a different workflow release.")
        return review

    def _activate(self, digest: str) -> None:
        write_atomic(self.root / "active", (digest + "\n").encode("ascii"), replace=True)

    def publish(self, digest: str, review_source: Path) -> None:
        self._release(digest)
        review = self._review(digest, review_source)
        write_atomic(self.root / "reviews" / f"{digest}.json", review.model_dump_json().encode())
        self._activate(digest)

    def rollback(self, digest: str) -> None:
        self._release(digest)
        self._review(digest, self.root / "reviews" / f"{digest}.json")
        self._activate(digest)

    def active(self) -> tuple[str, WorkflowRelease]:
        try:
            digest = read_limited(self.root / "active", 128).decode("ascii").strip()
        except (OSError, UnicodeError) as error:
            raise CatalogError("No active platform workflow release.") from error
        release = self._release(digest)
        self._review(digest, self.root / "reviews" / f"{digest}.json")
        return digest, release


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, required=True)
    commands = parser.add_subparsers(dest="action", required=True)
    stage = commands.add_parser("stage")
    stage.add_argument("manifest", type=Path)
    stage.add_argument("additional_manifests", nargs="*", type=Path)
    stage.add_argument("--version")
    publish = commands.add_parser("publish")
    publish.add_argument("digest")
    publish.add_argument("--review-record", required=True, type=Path)
    commands.add_parser("rollback").add_argument("digest")
    commands.add_parser("active")
    args = parser.parse_args()
    catalog = WorkflowCatalog(args.catalog)
    try:
        if args.action == "stage":
            print(catalog.stage(args.manifest, *args.additional_manifests, version=args.version))
        elif args.action == "publish":
            catalog.publish(args.digest, args.review_record)
        elif args.action == "rollback":
            catalog.rollback(args.digest)
        else:
            digest, release = catalog.active()
            print(f"{digest} {release.version} ({len(release.guides)} guides)")
    except (CatalogError, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
