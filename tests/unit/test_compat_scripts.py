"""Self-tests for the pinned Java compatibility oracle."""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from check_compat_metadata import validate  # noqa: E402
from check_sbetool_compat import differential_changes  # noqa: E402
from compatlib import (  # noqa: E402
    CompatibilityMetadataError,
    load_hash_manifest,
    verify_artifact,
    verify_fixture_tree,
    verify_reference_checkout,
)


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def test_repository_compatibility_metadata_is_consistent() -> None:
    requirements, rows, nonconformances = validate(ROOT)

    assert requirements == 15
    assert rows == 17
    assert nonconformances == 0


def test_hash_manifest_rejects_duplicate_fixture(tmp_path: Path) -> None:
    digest = "0" * 64
    manifest = tmp_path / "fixtures.sha256"
    manifest.write_text(
        f"{digest}  schema.xml\n{digest}  schema.xml\n", encoding="utf-8"
    )

    with pytest.raises(CompatibilityMetadataError, match="duplicate fixture"):
        load_hash_manifest(manifest)


def test_verify_artifact_handles_missing_and_wrong_digest(tmp_path: Path) -> None:
    artifact = tmp_path / "sbe-all.jar"

    with pytest.raises(CompatibilityMetadataError, match="missing SbeTool JAR"):
        verify_artifact(artifact, _digest(b"expected"), "SbeTool JAR")

    artifact.write_bytes(b"unexpected")
    with pytest.raises(CompatibilityMetadataError, match="SHA-256 mismatch"):
        verify_artifact(artifact, _digest(b"expected"), "SbeTool JAR")


def test_verify_fixture_tree_detects_content_and_membership_drift(
    tmp_path: Path,
) -> None:
    resources = tmp_path / "resources"
    resources.mkdir()
    fixture = resources / "schema.xml"
    fixture.write_bytes(b"<schema/>")
    hashes = {"schema.xml": _digest(b"<schema/>")}

    verify_fixture_tree(resources, hashes, 1)

    fixture.write_bytes(b"<changed/>")
    with pytest.raises(CompatibilityMetadataError, match="fixture digest mismatch"):
        verify_fixture_tree(resources, hashes, 1)

    fixture.write_bytes(b"<schema/>")
    (resources / "upgrade.xml").write_bytes(b"<schema/>")
    with pytest.raises(CompatibilityMetadataError, match="membership mismatch"):
        verify_fixture_tree(resources, hashes, 1)


def test_verify_fixture_tree_requires_deliberate_manifest_upgrade(
    tmp_path: Path,
) -> None:
    resources = tmp_path / "resources"
    resources.mkdir()
    (resources / "schema.xml").write_bytes(b"<schema/>")

    with pytest.raises(CompatibilityMetadataError, match="manifest has 1 fixtures; expected 2"):
        verify_fixture_tree(resources, {"schema.xml": _digest(b"<schema/>")}, 2)


def test_differential_policy_rejects_new_and_stale_entries() -> None:
    baseline = {("known.xml", True, False), ("resolved.xml", False, True)}
    actual = {("known.xml", True, False), ("new.xml", True, False)}

    introduced, stale = differential_changes(actual, baseline)

    assert introduced == [("new.xml", True, False)]
    assert stale == [("resolved.xml", False, True)]


def test_reference_checkout_rejects_non_git_fixture_copy(tmp_path: Path) -> None:
    resources = tmp_path / "sbe-tool/src/test/resources"
    resources.mkdir(parents=True)

    with pytest.raises(CompatibilityMetadataError, match="not in a readable reference checkout"):
        verify_reference_checkout(resources, "sbe-tool/src/test/resources", "0" * 40)
