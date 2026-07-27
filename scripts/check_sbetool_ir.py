#!/usr/bin/env python3
"""Compare pysbe IR with Java SbeTool for every accepted pinned fixture."""

from __future__ import annotations

import argparse
import json
import platform
import re
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from compatlib import (
    CompatibilityMetadataError,
    load_hash_manifest,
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
from pysbe.codegen import emit_module  # noqa: E402
from pysbe.ir import decode_ir, first_ir_difference  # noqa: E402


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


def _git_revision() -> str | None:
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout.strip() if result.returncode == 0 else None


def _generate_java_ir(fixture: Path, jar: Path, output: Path) -> tuple[Path | None, str]:
    result = subprocess.run(
        [
            "java",
            "--add-opens=java.base/jdk.internal.misc=ALL-UNNAMED",
            "-Dsbe.generate.stubs=false",
            "-Dsbe.generate.ir=true",
            f"-Dsbe.output.dir={output}",
            "-cp",
            str(jar),
            "uk.co.real_logic.sbe.SbeTool",
            str(fixture),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    diagnostic = "\n".join((result.stdout, result.stderr)).strip()[-1000:]
    if result.returncode != 0:
        return None, diagnostic
    outputs = list(output.glob("*.sbeir"))
    if len(outputs) != 1:
        raise CompatibilityMetadataError(
            f"{fixture}: SbeTool produced {len(outputs)} IR files, expected one"
        )
    return outputs[0], diagnostic


def _difference_json(difference: tuple[str, Any, Any] | None) -> dict[str, Any] | None:
    if difference is None:
        return None
    path, expected, actual = difference
    return {"path": path, "python": expected, "java_sbeir": actual}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resources-dir", required=True, type=Path)
    parser.add_argument("--sbe-jar", required=True, type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--allow-java-version-mismatch", action="store_true")
    args = parser.parse_args()

    try:
        reference = load_reference(ROOT / "tests/compat/UPSTREAM_SBETOOL.toml")
        hashes = load_hash_manifest(safe_repo_path(ROOT, reference.fixture_hash_manifest))
        resources = args.resources_dir.resolve()
        jar = args.sbe_jar.resolve()
        verify_artifact(jar, reference.artifact_sha256, "SbeTool JAR")
        verify_reference_checkout(resources, reference.resource_path, reference.commit)
        verify_fixture_tree(resources, hashes, reference.fixture_count)
        java_major, java_banner = _java_version()
        if java_major != reference.java_version and not args.allow_java_version_mismatch:
            raise CompatibilityMetadataError(
                f"Java {reference.java_version} is required; found {java_major}"
            )
    except CompatibilityMetadataError as exc:
        print(f"reference validation failed: {exc}", file=sys.stderr)
        return 2

    results: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="pysbe-ir-") as temporary:
        output_root = Path(temporary)
        for index, relative in enumerate(sorted(hashes)):
            fixture = resources / relative
            output = output_root / str(index)
            output.mkdir()
            try:
                ir_path, java_diagnostic = _generate_java_ir(fixture, jar, output)
                if ir_path is None:
                    results.append(
                        {
                            "fixture": relative,
                            "java_accepts": False,
                            "status": "not_applicable",
                            "java_diagnostic": java_diagnostic,
                            "difference": None,
                        }
                    )
                    continue
                python_ir = generate_ir(parse_schema(fixture, suppress_warnings=True))
                java_ir = decode_ir(ir_path)
                difference = first_ir_difference(python_ir, java_ir)
                xml_source = emit_module(python_ir, "CompatibilityFixture")
                ir_source = emit_module(java_ir, "CompatibilityFixture")
                source_equal = xml_source == ir_source
                compile(xml_source, relative, "exec")
                results.append(
                    {
                        "fixture": relative,
                        "java_accepts": True,
                        "status": (
                            "pass"
                            if difference is None and source_equal
                            else "fail"
                        ),
                        "java_diagnostic": None,
                        "difference": _difference_json(difference),
                        "generated_source_equal": source_equal,
                    }
                )
            except Exception as exc:
                results.append(
                    {
                        "fixture": relative,
                        "java_accepts": True,
                        "status": "error",
                        "java_diagnostic": None,
                        "difference": {
                            "path": "$",
                            "python": f"{type(exc).__name__}: {exc}",
                            "java_sbeir": None,
                        },
                    }
                )

    accepted = [item for item in results if item["java_accepts"]]
    failures = [item for item in accepted if item["status"] != "pass"]
    report = {
        "procedure": "sbetool-ir-differential-v1",
        "generated_at": datetime.now(UTC).isoformat(),
        "status": "pass" if not failures and len(accepted) == 70 else "fail",
        "requirements": ["SBE-IR-001", "SBE-IR-002", "SBE-CG-001"],
        "matrix_rows": ["CFG-IR-01", "CFG-IR-02"],
        "revision": _git_revision(),
        "environment": {
            "platform": platform.platform(),
            "python": sys.version,
            "java": java_banner,
        },
        "reference": {
            "version": reference.version,
            "commit": reference.commit,
            "artifact_sha256": reference.artifact_sha256,
        },
        "normalizations": [
            "schema description is excluded because Java .sbeir frame v0 does not serialize it",
            "types_by_name is excluded because it is derived from compared token streams",
            "IEEE NaN values compare by semantic NaN identity",
        ],
        "summary": {
            "fixtures": len(results),
            "java_accepted": len(accepted),
            "matched": len(accepted) - len(failures),
            "failed": len(failures),
        },
        "results": results,
    }
    if args.report is not None:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    summary = report["summary"]
    print(
        f"{report['status']}: {summary['matched']}/{summary['java_accepted']} "
        "accepted fixture IR streams matched"
    )
    for failure in failures[:10]:
        print(
            f"{failure['fixture']}: {failure['difference']}",
            file=sys.stderr,
        )
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
