import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)

Label = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9._-]{0,95}$")]
ScreenRoute = Annotated[str, StringConstraints(pattern=r"^[a-z0-9-]+(?:/[a-z0-9-]+)*$", max_length=128)]
FixtureLabel = Annotated[str, StringConstraints(pattern=r"^fixture-[a-z0-9][a-z0-9-]{0,63}$")]
TenantLabel = Annotated[str, StringConstraints(pattern=r"^synthetic-[a-z0-9][a-z0-9-]{0,63}$")]
Language = Literal["en", "hinglish"]
# What the chat API accepts. "hi" (Hindi, Devanagari) is translated at the API edge (his_ai/translation.py); the agent
# itself always runs in a Language above.
ChatLanguage = Literal["en", "hinglish", "hi"]
DIGEST = re.compile(r"[a-f0-9]{64}\Z")
MAX_RELEASE_BYTES = 1_048_576


class CatalogError(Exception):
    pass


class Section(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: Label
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2200)]
    keywords: tuple[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)], ...] = Field(
        min_length=1, max_length=20,
    )

    @field_validator("title", "text", "keywords")
    @classmethod
    def plain_content(cls, value):
        fields = value if isinstance(value, tuple) else (value,)
        for text in fields:
            if any(marker in text for marker in ("<", ">", "://")) or any(
                ord(char) < 32 and char not in "\n\t" for char in text
            ):
                raise ValueError("Use plain synthetic text without markup, links or control characters.")
        return value


class Guide(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: Label
    guide_version: Label
    feature_id: Label
    route_id: Label
    ui_version: Label
    language: Language
    tenant: TenantLabel
    roles: tuple[FixtureLabel, ...] = Field(min_length=1, max_length=12)
    owner: FixtureLabel
    classification: Literal["internal", "restricted"]
    source_uri: Annotated[str, StringConstraints(pattern=r"^fixture:[a-z0-9][a-z0-9._-]{0,95}$")]
    sections: tuple[Section, ...] = Field(min_length=1, max_length=16)

    @model_validator(mode="after")
    def unique_sections(self):
        if len(self.sections) != len({section.id for section in self.sections}):
            raise ValueError("Section IDs must be unique per guide.")
        return self


class Release(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    environment: Literal["synthetic"]
    version: FixtureLabel
    guides: tuple[Guide, ...] = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def unique_guides(self):
        keys = {(guide.tenant, guide.id, guide.language, guide.ui_version) for guide in self.guides}
        if len(self.guides) != len(keys):
            raise ValueError("A release must pick one guide revision per tenant, language and UI version.")
        return self


def read_limited(path: Path, max_bytes: int = MAX_RELEASE_BYTES) -> bytes:
    with path.open("rb") as file:
        data = file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise CatalogError("The catalog file exceeded its size limit.")
    return data


def write_atomic(path: Path, data: bytes, *, replace: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
            file.close()
            if replace:
                os.replace(temporary, path)
            else:
                os.link(temporary, path)
        except FileExistsError:
            if read_limited(path) != data:
                raise CatalogError("An immutable record already exists with different content.") from None
        finally:
            file.close()
            temporary.unlink(missing_ok=True)


class Catalog:
    def __init__(self, root: Path):
        self.root = root

    def stage(self, source: Path) -> str:
        try:
            release = Release.model_validate_json(read_limited(source))
        except (OSError, ValidationError) as error:
            raise CatalogError("The file is outside the synthetic guide schema.") from error
        data = release.model_dump_json().encode()
        if len(data) > MAX_RELEASE_BYTES:
            raise CatalogError("The normalized release exceeded its size limit.")
        digest = hashlib.sha256(data).hexdigest()
        write_atomic(self.root / "releases" / f"{digest}.json", data)
        return digest

    def release(self, digest: str) -> Release:
        if not DIGEST.fullmatch(digest):
            raise CatalogError("Expected a SHA-256 release digest.")
        try:
            data = read_limited(self.root / "releases" / f"{digest}.json")
            if hashlib.sha256(data).hexdigest() != digest:
                raise CatalogError("The release failed its integrity check.")
            return Release.model_validate_json(data)
        except (OSError, ValidationError) as error:
            raise CatalogError("The staged release is unavailable.") from error

    def review(self, digest: str, reviewer: str) -> None:
        self.release(digest)
        if re.fullmatch(r"fixture-[a-z0-9][a-z0-9-]{0,63}", reviewer) is None:
            raise CatalogError("The reviewer must be a synthetic fixture identity.")
        record = json.dumps({"digest": digest, "reviewer": reviewer}).encode()
        write_atomic(self.root / "reviews" / f"{digest}.json", record)

    def require_review(self, digest: str) -> None:
        try:
            record = json.loads(read_limited(self.root / "reviews" / f"{digest}.json", 1024))
        except (OSError, ValueError) as error:
            raise CatalogError("The release requires a synthetic review record.") from error
        if (not isinstance(record, dict) or record.get("digest") != digest
                or not isinstance(record.get("reviewer"), str)
                or re.fullmatch(r"fixture-[a-z0-9][a-z0-9-]{0,63}", record["reviewer"]) is None):
            raise CatalogError("The synthetic review record is invalid.")

    def publish(self, digest: str) -> None:
        self.release(digest)
        self.require_review(digest)
        write_atomic(self.root / "active", (digest + "\n").encode(), replace=True)

    def active(self) -> tuple[str, Release]:
        try:
            digest = read_limited(self.root / "active", 128).decode("ascii").strip()
        except (OSError, ValueError) as error:
            raise CatalogError("There is no valid active synthetic release.") from error
        release = self.release(digest)
        self.require_review(digest)
        return digest, release
