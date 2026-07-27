"""Codegen orchestration helpers."""

from __future__ import annotations

from pathlib import Path

from pysbe.codegen.emitter import emit_module
from pysbe.codegen.naming import class_name, sanitize_identifier
from pysbe.ir import IrSchema


def module_name_from_ir(ir: IrSchema) -> str:
    """Derive generated module name from IR package metadata."""

    if ir.package_name:
        return class_name(ir.package_name.replace(".", "_"))
    return "Schema"


def generate_from_ir(
    ir: IrSchema,
    *,
    output_dir: str | Path,
    module_name: str | None = None,
    pythonic_properties: bool = True,
    overwrite: bool = False,
) -> tuple[str, Path, str]:
    """Generate Python codec module text from IR and write it to disk.

    ``pythonic_properties`` is a compatibility parameter; property facades are
    now generated whenever a codec has scalar fixed fields.
    """

    if module_name:
        resolved_name = sanitize_identifier(module_name)
    else:
        resolved_name = module_name_from_ir(ir)
    output_base = Path(output_dir)
    output_base.mkdir(parents=True, exist_ok=True)
    output_path = output_base / f"{resolved_name}.py"
    if output_path.exists() and not overwrite:
        raise FileExistsError(
            f"Output file already exists: {output_path}. Pass overwrite=True to replace it."
        )

    code = emit_module(ir, resolved_name, pythonic_properties=pythonic_properties)
    output_path.write_text(code, encoding="utf-8")
    return resolved_name, output_path, code
