"""Shared validation helpers for the pinned SbeTool compatibility oracle."""

from __future__ import annotations

import hashlib
import re
import subprocess
import tomllib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
REQUIREMENT_RE = re.compile(r"^SBE-[A-Z]+-\d{3}$")
CONFIG_RE = re.compile(r"^CFG-[A-Z]+-\d{2}$")
NONCONFORMANCE_RE = re.compile(r"^NC-[A-Z]+-\d{3}$")
IMPLEMENTATION_STATES = {"planned", "partial", "implemented", "not_applicable"}
EVIDENCE_STATES = {"missing", "partial", "verified", "not_applicable"}
GATE_STATES = {"planned", "partial", "passed", "blocked"}
MATRIX_STATES = {"gap", "partial", "covered"}


class CompatibilityMetadataError(ValueError):
    """Raised when compatibility metadata or a pinned artifact is invalid."""


@dataclass(frozen=True)
class Reference:
    """Pinned SbeTool reference metadata."""

    repository: str
    version: str
    tag: str
    commit: str
    resource_path: str
    fixture_count: int
    fixture_hash_manifest: str
    java_version: str
    maven_coordinate: str
    artifact_url: str
    artifact_sha256: str


@dataclass(frozen=True)
class Nonconformance:
    """One accepted Java/Python differential."""

    id: str
    fixture: str
    java_accepts: bool
    python_accepts: bool
    category: str
    requirement_ids: tuple[str, ...]
    status: str
    detail: str

    @property
    def decision(self) -> tuple[str, bool, bool]:
        return (self.fixture, self.java_accepts, self.python_accepts)


def load_toml(path: Path) -> dict[str, Any]:
    """Load a TOML document with a compatibility-specific error."""

    if not path.is_file():
        raise CompatibilityMetadataError(f"missing metadata file: {path}")
    try:
        with path.open("rb") as stream:
            return tomllib.load(stream)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise CompatibilityMetadataError(f"cannot read {path}: {exc}") from exc


def _required_string(data: dict[str, Any], key: str, source: Path) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise CompatibilityMetadataError(f"{source}: {key} must be a non-empty string")
    return value


def load_reference(path: Path) -> Reference:
    """Load and validate the pinned reference declaration."""

    data = load_toml(path)
    if data.get("schema_version") != 1:
        raise CompatibilityMetadataError(f"{path}: schema_version must be 1")
    fixture_count = data.get("fixture_count")
    if not isinstance(fixture_count, int) or isinstance(fixture_count, bool):
        raise CompatibilityMetadataError(f"{path}: fixture_count must be an integer")
    reference = Reference(
        repository=_required_string(data, "repository", path),
        version=_required_string(data, "version", path),
        tag=_required_string(data, "tag", path),
        commit=_required_string(data, "commit", path),
        resource_path=_required_string(data, "resource_path", path),
        fixture_count=fixture_count,
        fixture_hash_manifest=_required_string(data, "fixture_hash_manifest", path),
        java_version=_required_string(data, "java_version", path),
        maven_coordinate=_required_string(data, "maven_coordinate", path),
        artifact_url=_required_string(data, "artifact_url", path),
        artifact_sha256=_required_string(data, "artifact_sha256", path),
    )
    if not re.fullmatch(r"[0-9a-f]{40}", reference.commit):
        raise CompatibilityMetadataError(f"{path}: commit must be a full lowercase Git SHA")
    if not SHA256_RE.fullmatch(reference.artifact_sha256):
        raise CompatibilityMetadataError(f"{path}: artifact_sha256 is invalid")
    if reference.fixture_count <= 0:
        raise CompatibilityMetadataError(f"{path}: fixture_count must be positive")
    return reference


def safe_repo_path(root: Path, relative: str) -> Path:
    """Resolve a repository-relative path without permitting traversal."""

    posix = PurePosixPath(relative)
    if posix.is_absolute() or ".." in posix.parts:
        raise CompatibilityMetadataError(f"unsafe repository-relative path: {relative}")
    target = (root / Path(*posix.parts)).resolve()
    try:
        target.relative_to(root.resolve())
    except ValueError as exc:
        raise CompatibilityMetadataError(f"path escapes repository root: {relative}") from exc
    return target


def load_hash_manifest(path: Path) -> dict[str, str]:
    """Load a sha256sum-compatible fixture manifest."""

    if not path.is_file():
        raise CompatibilityMetadataError(f"missing fixture hash manifest: {path}")
    entries: dict[str, str] = {}
    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        parts = raw_line.split(maxsplit=1)
        if len(parts) != 2 or not SHA256_RE.fullmatch(parts[0]):
            raise CompatibilityMetadataError(f"{path}:{line_number}: invalid SHA-256 entry")
        relative = parts[1].removeprefix("*").strip()
        posix = PurePosixPath(relative)
        if (
            not relative.endswith(".xml")
            or posix.is_absolute()
            or ".." in posix.parts
            or relative in entries
        ):
            raise CompatibilityMetadataError(
                f"{path}:{line_number}: invalid or duplicate fixture path {relative!r}"
            )
        entries[relative] = parts[0]
    return entries


def sha256_file(path: Path) -> str:
    """Return a file's lowercase SHA-256 digest."""

    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_artifact(path: Path, expected_sha256: str, label: str) -> None:
    """Verify that an artifact exists and exactly matches its pinned digest."""

    if not path.is_file():
        raise CompatibilityMetadataError(f"missing {label}: {path}")
    actual = sha256_file(path)
    if actual != expected_sha256:
        raise CompatibilityMetadataError(
            f"{label} SHA-256 mismatch: expected {expected_sha256}, got {actual}"
        )


def verify_fixture_tree(
    resources_dir: Path, expected_hashes: dict[str, str], expected_count: int
) -> None:
    """Verify exact membership and content of the pinned XML fixture tree."""

    if not resources_dir.is_dir():
        raise CompatibilityMetadataError(f"missing fixture directory: {resources_dir}")
    actual_paths = {
        path.relative_to(resources_dir).as_posix()
        for path in resources_dir.rglob("*.xml")
        if path.is_file()
    }
    expected_paths = set(expected_hashes)
    if len(expected_hashes) != expected_count:
        raise CompatibilityMetadataError(
            f"manifest has {len(expected_hashes)} fixtures; expected {expected_count}"
        )
    missing = sorted(expected_paths - actual_paths)
    unexpected = sorted(actual_paths - expected_paths)
    if missing or unexpected:
        raise CompatibilityMetadataError(
            f"fixture membership mismatch; missing={missing}, unexpected={unexpected}"
        )
    changed = [
        relative
        for relative, expected in expected_hashes.items()
        if sha256_file(resources_dir / relative) != expected
    ]
    if changed:
        raise CompatibilityMetadataError(f"fixture digest mismatch: {sorted(changed)}")


def verify_reference_checkout(
    resources_dir: Path, resource_path: str, expected_commit: str
) -> Path:
    """Verify that a fixture root belongs to the exact pinned Git commit."""

    relative_parts = PurePosixPath(resource_path).parts
    checkout = resources_dir.resolve()
    for _ in relative_parts:
        checkout = checkout.parent
    expected_resources = checkout.joinpath(*relative_parts).resolve()
    if expected_resources != resources_dir.resolve():
        raise CompatibilityMetadataError(
            f"fixture directory must end with pinned resource path {resource_path}"
        )
    process = subprocess.run(
        ["git", "-C", str(checkout), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    actual_commit = process.stdout.strip()
    if process.returncode != 0:
        raise CompatibilityMetadataError(
            f"fixture directory is not in a readable reference checkout: {checkout}"
        )
    if actual_commit != expected_commit:
        raise CompatibilityMetadataError(
            f"reference commit mismatch: expected {expected_commit}, got {actual_commit}"
        )
    return checkout


def load_nonconformances(path: Path) -> list[Nonconformance]:
    """Load and validate the known differential ledger."""

    data = load_toml(path)
    if data.get("schema_version") != 1:
        raise CompatibilityMetadataError(f"{path}: schema_version must be 1")
    raw_items = data.get("nonconformances")
    if not isinstance(raw_items, list):
        raise CompatibilityMetadataError(f"{path}: nonconformances must be an array")
    result: list[Nonconformance] = []
    for index, item in enumerate(raw_items):
        if not isinstance(item, dict):
            raise CompatibilityMetadataError(f"{path}: nonconformance {index} is not a table")
        try:
            nonconformance = Nonconformance(
                id=str(item["id"]),
                fixture=str(item["fixture"]),
                java_accepts=item["java_accepts"],
                python_accepts=item["python_accepts"],
                category=str(item["category"]),
                requirement_ids=tuple(item["requirement_ids"]),
                status=str(item["status"]),
                detail=str(item["detail"]),
            )
        except (KeyError, TypeError) as exc:
            raise CompatibilityMetadataError(
                f"{path}: malformed nonconformance {index}: {exc}"
            ) from exc
        if not NONCONFORMANCE_RE.fullmatch(nonconformance.id):
            raise CompatibilityMetadataError(f"{path}: invalid ID {nonconformance.id!r}")
        if type(nonconformance.java_accepts) is not bool or type(
            nonconformance.python_accepts
        ) is not bool:
            raise CompatibilityMetadataError(
                f"{path}: {nonconformance.id} decisions must be booleans"
            )
        if nonconformance.java_accepts == nonconformance.python_accepts:
            raise CompatibilityMetadataError(
                f"{path}: {nonconformance.id} is not a differential"
            )
        if nonconformance.status not in {"open", "resolved"}:
            raise CompatibilityMetadataError(
                f"{path}: {nonconformance.id} status must be open or resolved"
            )
        if not nonconformance.category or not nonconformance.detail:
            raise CompatibilityMetadataError(
                f"{path}: {nonconformance.id} needs category and detail"
            )
        result.append(nonconformance)
    ids = [item.id for item in result]
    decisions = [item.decision for item in result]
    if len(ids) != len(set(ids)) or len(decisions) != len(set(decisions)):
        raise CompatibilityMetadataError(f"{path}: duplicate ID or differential")
    return result
