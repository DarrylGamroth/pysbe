"""Stable structural comparison for XML-derived and serialized SBE IR."""

from __future__ import annotations

import math
from dataclasses import asdict
from typing import Any, cast

from pysbe.ir.model import IrSchema


def _stable(value: Any) -> Any:
    if isinstance(value, float) and math.isnan(value):
        return "NaN"
    if isinstance(value, dict):
        return {key: _stable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_stable(item) for item in value]
    return value


def ir_signature(ir: IrSchema) -> dict[str, Any]:
    """Return the complete metadata/token signature serialized by Java ``.sbeir``.

    Schema descriptions are deliberately excluded because the Java IR frame format
    does not serialize them. ``types_by_name`` is also excluded because it is a
    deterministic index derived from the header and message token streams.
    """

    return cast(
        dict[str, Any],
        _stable(
        {
            "package_name": ir.package_name,
            "namespace_name": ir.namespace_name,
            "id": ir.id,
            "version": ir.version,
            "semantic_version": ir.semantic_version,
            "byte_order": ir.byte_order,
            "namespaces": list(ir.namespaces),
            "header_tokens": [asdict(token) for token in ir.header_tokens],
            "messages": {
                str(message_id): [asdict(token) for token in tokens]
                for message_id, tokens in sorted(ir.messages_by_id.items())
            },
        }
        ),
    )


def first_ir_difference(
    expected: IrSchema, actual: IrSchema
) -> tuple[str, Any, Any] | None:
    """Return the first deterministic signature difference, if any."""

    def compare(path: str, left: Any, right: Any) -> tuple[str, Any, Any] | None:
        if type(left) is not type(right):
            return path, left, right
        if isinstance(left, dict):
            if left.keys() != right.keys():
                return f"{path}.keys", list(left), list(right)
            for key in left:
                difference = compare(f"{path}.{key}", left[key], right[key])
                if difference is not None:
                    return difference
            return None
        if isinstance(left, list):
            if len(left) != len(right):
                return f"{path}.length", len(left), len(right)
            for index, (left_item, right_item) in enumerate(
                zip(left, right, strict=True)
            ):
                difference = compare(
                    f"{path}[{index}]", left_item, right_item
                )
                if difference is not None:
                    return difference
            return None
        return None if left == right else (path, left, right)

    return compare("$", ir_signature(expected), ir_signature(actual))
