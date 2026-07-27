from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from pysbe import generate_ir, parse_schema
from pysbe.ir import decode_ir, first_ir_difference


@pytest.mark.integration
def test_xinclude_ir_matches_java_reference(tmp_path: Path) -> None:
    resources_value = os.environ.get("SBE_REFERENCE_RESOURCES")
    jar_value = os.environ.get("SBE_JAR_PATH")
    if not resources_value or not jar_value:
        pytest.skip("pinned Java reference resources are unavailable")
    fixture = Path(resources_value) / "sub" / "basic-schema.xml"
    result = subprocess.run(
        [
            "java",
            "--add-opens=java.base/jdk.internal.misc=ALL-UNNAMED",
            "-Dsbe.generate.stubs=false",
            "-Dsbe.generate.ir=true",
            "-Dsbe.xinclude.aware=true",
            f"-Dsbe.output.dir={tmp_path}",
            "-cp",
            jar_value,
            "uk.co.real_logic.sbe.SbeTool",
            str(fixture),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    java_ir = decode_ir(next(tmp_path.glob("*.sbeir")))
    python_ir = generate_ir(parse_schema(fixture, xinclude=True))
    assert first_ir_difference(python_ir, java_ir) is None
