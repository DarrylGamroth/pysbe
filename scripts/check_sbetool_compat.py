#!/usr/bin/env python3
"""Compare pysbe acceptance with the pinned Java SbeTool fixture corpus."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from compatlib import (
    CompatibilityMetadataError,
    load_hash_manifest,
    load_nonconformances,
    load_reference,
    safe_repo_path,
    verify_artifact,
    verify_fixture_tree,
    verify_reference_checkout,
)

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from pysbe import generate_ir, parse_schema  # noqa: E402


@dataclass(frozen=True)
class FixtureResult:
    """Acceptance result for one upstream fixture."""

    fixture: str
    java_accepts: bool
    python_accepts: bool
    java_error: str | None
    python_error: str | None

    @property
    def decision(self) -> tuple[str, bool, bool]:
        return (self.fixture, self.java_accepts, self.python_accepts)


def _last_error(output: str) -> str | None:
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    return lines[-1][-1000:] if lines else None


def _run_java(fixture: Path, jar: Path, output_dir: Path) -> tuple[bool, str | None]:
    command = [
        "java",
        "--add-opens=java.base/jdk.internal.misc=ALL-UNNAMED",
        "-Dsbe.generate.stubs=false",
        "-Dsbe.generate.ir=true",
        f"-Dsbe.output.dir={output_dir}",
        "-cp",
        str(jar),
        "uk.co.real_logic.sbe.SbeTool",
        str(fixture),
    ]
    process = subprocess.run(command, capture_output=True, text=True, check=False)
    combined = "\n".join((process.stdout, process.stderr))
    return process.returncode == 0, None if process.returncode == 0 else _last_error(combined)


def _run_python(fixture: Path) -> tuple[bool, str | None]:
    try:
        generate_ir(parse_schema(fixture, suppress_warnings=True))
    except Exception as exc:  # Differential harness must classify every parser failure.
        return False, f"{type(exc).__name__}: {exc}"[-1000:]
    return True, None


def _evaluate_fixture(
    relative: str, resources_dir: Path, jar: Path, output_root: Path
) -> FixtureResult:
    fixture = resources_dir / relative
    output_dir = output_root / relative.replace("/", "__").removesuffix(".xml")
    output_dir.mkdir(parents=True)
    java_accepts, java_error = _run_java(fixture, jar, output_dir)
    python_accepts, python_error = _run_python(fixture)
    return FixtureResult(relative, java_accepts, python_accepts, java_error, python_error)


def _java_version() -> tuple[str, str]:
    try:
        process = subprocess.run(
            ["java", "-version"], capture_output=True, text=True, check=False
        )
    except FileNotFoundError as exc:
        raise CompatibilityMetadataError("java executable is unavailable") from exc
    output = "\n".join((process.stdout, process.stderr)).strip()
    match = re.search(r'version "(?P<version>\d+)(?:\.[^"]*)?"', output)
    if process.returncode != 0 or match is None:
        raise CompatibilityMetadataError(f"cannot determine Java version: {output}")
    return match.group("version"), output.splitlines()[0]


def _git_revision(root: Path) -> str | None:
    process = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=False
    )
    return process.stdout.strip() if process.returncode == 0 else None


def differential_changes(
    actual: set[tuple[str, bool, bool]], expected: set[tuple[str, bool, bool]]
) -> tuple[list[tuple[str, bool, bool]], list[tuple[str, bool, bool]]]:
    """Return newly introduced and stale differentials in stable order."""

    return sorted(actual - expected), sorted(expected - actual)


def _report(
    reference: Any,
    resources_dir: Path,
    jar: Path,
    java_banner: str,
    results: list[FixtureResult],
    expected: set[tuple[str, bool, bool]],
    status: str,
) -> dict[str, Any]:
    mismatches = [result for result in results if result.java_accepts != result.python_accepts]
    return {
        "procedure": "sbetool-acceptance-differential-v1",
        "generated_at": datetime.now(UTC).isoformat(),
        "status": status,
        "requirements": ["SBE-REF-001", "SBE-XML-001"],
        "matrix_rows": ["CFG-REF-01", "CFG-XML-01"],
        "revision": _git_revision(ROOT),
        "environment": {
            "platform": platform.platform(),
            "python": sys.version,
            "java": java_banner,
            "cpu_count": os.cpu_count(),
        },
        "reference": {
            **asdict(reference),
            "resources_dir": str(resources_dir),
            "jar": str(jar),
        },
        "summary": {
            "fixtures": len(results),
            "java_accepted": sum(result.java_accepts for result in results),
            "python_accepted": sum(result.python_accepts for result in results),
            "actual_differentials": len(mismatches),
            "expected_differentials": len(expected),
        },
        "results": [
            {
                **asdict(result),
                "mismatch": result.java_accepts != result.python_accepts,
            }
            for result in results
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resources-dir", required=True, type=Path)
    parser.add_argument("--sbe-jar", required=True, type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 1))
    parser.add_argument(
        "--allow-java-version-mismatch",
        action="store_true",
        help="permit a non-reference JVM for local diagnostics; CI must not use this",
    )
    args = parser.parse_args()
    try:
        if args.jobs < 1:
            raise CompatibilityMetadataError("--jobs must be at least 1")
        reference = load_reference(ROOT / "tests/compat/UPSTREAM_SBETOOL.toml")
        hashes = load_hash_manifest(safe_repo_path(ROOT, reference.fixture_hash_manifest))
        verify_artifact(args.sbe_jar.resolve(), reference.artifact_sha256, "SbeTool JAR")
        verify_reference_checkout(
            args.resources_dir.resolve(), reference.resource_path, reference.commit
        )
        verify_fixture_tree(args.resources_dir.resolve(), hashes, reference.fixture_count)
        java_major, java_banner = _java_version()
        if java_major != reference.java_version and not args.allow_java_version_mismatch:
            raise CompatibilityMetadataError(
                f"Java {reference.java_version} is required; found {java_major}"
            )
        if java_major != reference.java_version:
            print(
                f"warning: running local diagnostics with Java {java_major}; "
                f"the reference environment is Java {reference.java_version}",
                file=sys.stderr,
            )
        nonconformances = load_nonconformances(
            ROOT / "tests/compat/nonconformances.toml"
        )
        expected = {
            item.decision for item in nonconformances if item.status == "open"
        }
    except CompatibilityMetadataError as exc:
        print(f"reference validation failed: {exc}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="pysbe-sbetool-") as temporary:
        output_root = Path(temporary)
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as executor:
            futures = [
                executor.submit(
                    _evaluate_fixture,
                    relative,
                    args.resources_dir.resolve(),
                    args.sbe_jar.resolve(),
                    output_root,
                )
                for relative in sorted(hashes)
            ]
            results = sorted((future.result() for future in futures), key=lambda item: item.fixture)

    actual = {
        result.decision for result in results if result.java_accepts != result.python_accepts
    }
    introduced, stale = differential_changes(actual, expected)
    status = "pass" if not introduced and not stale else "fail"
    report = _report(
        reference,
        args.resources_dir.resolve(),
        args.sbe_jar.resolve(),
        java_banner,
        results,
        expected,
        status,
    )
    report["differential_change"] = {
        "introduced": [list(item) for item in introduced],
        "stale": [list(item) for item in stale],
    }
    if args.report is not None:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    summary = report["summary"]
    print(
        f"{status}: {summary['fixtures']} fixtures; "
        f"Java accepted {summary['java_accepted']}; "
        f"Python accepted {summary['python_accepted']}; "
        f"{summary['actual_differentials']} known differentials"
    )
    if introduced:
        print(f"new or changed differentials: {introduced}", file=sys.stderr)
    if stale:
        print(f"stale nonconformances (remove or resolve them): {stale}", file=sys.stderr)
    return 0 if status == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
