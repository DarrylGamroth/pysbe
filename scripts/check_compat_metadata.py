#!/usr/bin/env python3
"""Validate the maintained compatibility specification and machine-readable ledgers."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any

from compatlib import (
    CONFIG_RE,
    EVIDENCE_STATES,
    GATE_STATES,
    IMPLEMENTATION_STATES,
    MATRIX_STATES,
    REQUIREMENT_RE,
    CompatibilityMetadataError,
    Reference,
    load_hash_manifest,
    load_nonconformances,
    load_reference,
    load_toml,
    safe_repo_path,
)


def _string_list(value: Any, label: str) -> list[str]:
    if not isinstance(value, list) or not all(
        isinstance(item, str) and item for item in value
    ):
        raise CompatibilityMetadataError(f"{label} must be an array of non-empty strings")
    return value


def _validate_links(root: Path, links: list[str], label: str) -> None:
    for link in links:
        relative = link.split("#", 1)[0]
        if not safe_repo_path(root, relative).exists():
            raise CompatibilityMetadataError(f"{label} references missing path: {relative}")


def _validate_reference_consistency(root: Path, reference: Reference) -> None:
    if reference.tag != reference.version:
        raise CompatibilityMetadataError("reference tag and version must match")
    if not reference.maven_coordinate.endswith(f":{reference.version}"):
        raise CompatibilityMetadataError("Maven coordinate does not match reference version")
    if f"/{reference.version}/sbe-all-{reference.version}.jar" not in reference.artifact_url:
        raise CompatibilityMetadataError("artifact URL does not match reference version")

    specification = (root / "docs/SBETOOL_COMPATIBILITY.md").read_text(encoding="utf-8")
    workflow = (root / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    expected_fragments = {
        "specification": (
            specification,
            [
                reference.version,
                reference.commit,
                str(reference.fixture_count),
                reference.maven_coordinate,
                f"Java {reference.java_version}",
            ],
        ),
        "CI workflow": (
            workflow,
            [reference.version, reference.commit, f'JAVA_VERSION: "{reference.java_version}"'],
        ),
    }
    for label, (text, fragments) in expected_fragments.items():
        missing = [fragment for fragment in fragments if fragment not in text]
        if missing:
            raise CompatibilityMetadataError(
                f"{label} is inconsistent with reference metadata; missing {missing}"
            )


def _validate_traceability(root: Path) -> set[str]:
    path = root / "tests/compat/traceability.toml"
    data = load_toml(path)
    if data.get("schema_version") != 1:
        raise CompatibilityMetadataError(f"{path}: schema_version must be 1")
    requirements = data.get("requirements")
    gates = data.get("gates")
    if not isinstance(requirements, list) or not isinstance(gates, list):
        raise CompatibilityMetadataError(f"{path}: requirements and gates must be arrays")
    ids: set[str] = set()
    for item in requirements:
        if not isinstance(item, dict):
            raise CompatibilityMetadataError(f"{path}: requirement must be a table")
        requirement_id = str(item.get("id", ""))
        if not REQUIREMENT_RE.fullmatch(requirement_id) or requirement_id in ids:
            raise CompatibilityMetadataError(f"{path}: invalid or duplicate ID {requirement_id!r}")
        ids.add(requirement_id)
        implementation = str(item.get("implementation_state", ""))
        evidence = str(item.get("evidence_state", ""))
        if implementation not in IMPLEMENTATION_STATES or evidence not in EVIDENCE_STATES:
            raise CompatibilityMetadataError(f"{path}: invalid state for {requirement_id}")
        source = str(item.get("source", ""))
        if not source.startswith("docs/") or "#" not in source:
            raise CompatibilityMetadataError(f"{path}: invalid source for {requirement_id}")
        _validate_links(root, [source], requirement_id)
        implementation_links = _string_list(
            item.get("implementation_links"), f"{requirement_id}.implementation_links"
        )
        evidence_links = _string_list(
            item.get("evidence_links"), f"{requirement_id}.evidence_links"
        )
        _validate_links(root, implementation_links + evidence_links, requirement_id)
        gaps = _string_list(item.get("remaining_gaps"), f"{requirement_id}.remaining_gaps")
        if implementation == "implemented" and evidence == "verified" and gaps:
            raise CompatibilityMetadataError(
                f"{path}: closed requirement {requirement_id} still has gaps"
            )

    specification = root / "docs/SBETOOL_COMPATIBILITY.md"
    spec_text = specification.read_text(encoding="utf-8")
    spec_ids = set(
        re.findall(r"\bSBE-[A-Z]+-\d{3}\b", spec_text)
    )
    if spec_ids != ids:
        raise CompatibilityMetadataError(
            f"specification/ledger ID mismatch; missing={sorted(spec_ids - ids)}, "
            f"unknown={sorted(ids - spec_ids)}"
        )
    for requirement_id in ids:
        if f"{requirement_id} —" not in spec_text:
            raise CompatibilityMetadataError(
                f"{specification}: missing canonical heading for {requirement_id}"
            )

    gate_ids: set[str] = set()
    gated_requirements: set[str] = set()
    for gate in gates:
        if not isinstance(gate, dict):
            raise CompatibilityMetadataError(f"{path}: gate must be a table")
        gate_id = str(gate.get("id", ""))
        if not gate_id.startswith("G-") or gate_id in gate_ids:
            raise CompatibilityMetadataError(f"{path}: invalid or duplicate gate {gate_id!r}")
        gate_ids.add(gate_id)
        state = str(gate.get("state", ""))
        if state not in GATE_STATES:
            raise CompatibilityMetadataError(f"{path}: invalid state for {gate_id}")
        requirement_ids = set(_string_list(gate.get("requirements"), gate_id))
        unknown = requirement_ids - ids
        if unknown:
            raise CompatibilityMetadataError(
                f"{path}: {gate_id} references unknown requirements {sorted(unknown)}"
            )
        gated_requirements.update(requirement_ids)
        evidence = _string_list(gate.get("acceptance_evidence"), f"{gate_id}.evidence")
        _validate_links(root, evidence, gate_id)
        if state == "passed" and not evidence:
            raise CompatibilityMetadataError(f"{path}: passed gate {gate_id} needs evidence")
    if gated_requirements != ids:
        raise CompatibilityMetadataError(
            f"{path}: ungated requirements: {sorted(ids - gated_requirements)}"
        )
    return ids


def _validate_matrix(root: Path, requirement_ids: set[str]) -> set[str]:
    path = root / "tests/compat/matrix.toml"
    data = load_toml(path)
    if data.get("schema_version") != 1 or not isinstance(data.get("rows"), list):
        raise CompatibilityMetadataError(f"{path}: invalid matrix document")
    row_ids: set[str] = set()
    covered_requirements: set[str] = set()
    for row in data["rows"]:
        if not isinstance(row, dict):
            raise CompatibilityMetadataError(f"{path}: row must be a table")
        row_id = str(row.get("id", ""))
        if not CONFIG_RE.fullmatch(row_id) or row_id in row_ids:
            raise CompatibilityMetadataError(f"{path}: invalid or duplicate ID {row_id!r}")
        row_ids.add(row_id)
        status = str(row.get("status", ""))
        if status not in MATRIX_STATES:
            raise CompatibilityMetadataError(f"{path}: invalid status for {row_id}")
        requirements = set(_string_list(row.get("requirement_ids"), row_id))
        unknown = requirements - requirement_ids
        if unknown:
            raise CompatibilityMetadataError(
                f"{path}: {row_id} references unknown requirements {sorted(unknown)}"
            )
        covered_requirements.update(requirements)
        _string_list(row.get("axes"), f"{row_id}.axes")
        _string_list(row.get("permutations"), f"{row_id}.permutations")
        gaps = _string_list(row.get("remaining_gaps"), f"{row_id}.remaining_gaps")
        if status == "covered" and gaps:
            raise CompatibilityMetadataError(f"{path}: covered row {row_id} still has gaps")
        if status != "covered" and not gaps:
            raise CompatibilityMetadataError(f"{path}: open row {row_id} must describe gaps")
    missing = requirement_ids - covered_requirements
    if missing:
        raise CompatibilityMetadataError(
            f"{path}: requirements absent from matrix: {sorted(missing)}"
        )
    return row_ids


def validate(root: Path) -> tuple[int, int, int]:
    """Validate all compatibility metadata and return summary counts."""

    reference_path = root / "tests/compat/UPSTREAM_SBETOOL.toml"
    reference = load_reference(reference_path)
    _validate_reference_consistency(root, reference)
    manifest_path = safe_repo_path(root, reference.fixture_hash_manifest)
    hashes = load_hash_manifest(manifest_path)
    if len(hashes) != reference.fixture_count:
        raise CompatibilityMetadataError(
            f"{manifest_path}: has {len(hashes)} entries, expected {reference.fixture_count}"
        )
    requirement_ids = _validate_traceability(root)
    matrix_ids = _validate_matrix(root, requirement_ids)
    nonconformances = load_nonconformances(root / "tests/compat/nonconformances.toml")
    unknown_fixtures = {item.fixture for item in nonconformances} - set(hashes)
    if unknown_fixtures:
        raise CompatibilityMetadataError(
            f"nonconformances reference unknown fixtures: {sorted(unknown_fixtures)}"
        )
    for item in nonconformances:
        unknown_requirements = set(item.requirement_ids) - requirement_ids
        if unknown_requirements:
            raise CompatibilityMetadataError(
                f"{item.id} references unknown requirements: {sorted(unknown_requirements)}"
            )
    return len(requirement_ids), len(matrix_ids), len(nonconformances)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root", type=Path, default=Path(__file__).resolve().parents[1], help="repository root"
    )
    args = parser.parse_args()
    try:
        requirements, rows, nonconformances = validate(args.root.resolve())
    except CompatibilityMetadataError as exc:
        print(f"compatibility metadata invalid: {exc}", file=sys.stderr)
        return 1
    print(
        f"compatibility metadata valid: {requirements} requirements, "
        f"{rows} matrix rows, {nonconformances} known differentials"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
