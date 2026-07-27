from __future__ import annotations

from pathlib import Path

import pytest

from pysbe import generate_ir
from pysbe.parser import ValidationError, parse_schema

XI = "http://www.w3.org/2001/XInclude"


def _root(include: str) -> str:
    return f"""
    <messageSchema xmlns:xi="{XI}" package="included" id="7">
      {include}
      <message name="Ping" id="1">
        <field name="value" id="1" type="uint32"/>
      </message>
    </messageSchema>
    """.strip()


def _types() -> str:
    return """
    <types>
      <composite name="messageHeader">
        <type name="blockLength" primitiveType="uint16"/>
        <type name="templateId" primitiveType="uint16"/>
        <type name="schemaId" primitiveType="uint16"/>
        <type name="version" primitiveType="uint16"/>
      </composite>
    </types>
    """.strip()


def test_relative_and_nested_xinclude_are_resolved(tmp_path: Path) -> None:
    nested = tmp_path / "nested"
    nested.mkdir()
    (nested / "header.xml").write_text(
        """
        <composite name="messageHeader">
          <type name="blockLength" primitiveType="uint16"/>
          <type name="templateId" primitiveType="uint16"/>
          <type name="schemaId" primitiveType="uint16"/>
          <type name="version" primitiveType="uint16"/>
        </composite>
        """.strip(),
        encoding="utf-8",
    )
    (tmp_path / "common.xml").write_text(
        f'<types xmlns:xi="{XI}"><xi:include href="nested/header.xml"/></types>',
        encoding="utf-8",
    )
    (tmp_path / "schema.xml").write_text(
        _root('<xi:include href="common.xml"/>'), encoding="utf-8"
    )
    parsed = parse_schema(tmp_path / "schema.xml", xinclude=True)
    assert parsed.header_type == "messageHeader"
    assert generate_ir(parsed).message(1) is not None


def test_xinclude_is_disabled_by_default(tmp_path: Path) -> None:
    (tmp_path / "types.xml").write_text(_types(), encoding="utf-8")
    schema = tmp_path / "schema.xml"
    schema.write_text(_root('<xi:include href="types.xml"/>'), encoding="utf-8")
    with pytest.raises(ValidationError, match="headerType"):
        parse_schema(schema)


@pytest.mark.parametrize(
    ("include", "error"),
    [
        ('<xi:include href="missing.xml"/>', "not found"),
        ('<xi:include href="https://example.invalid/types.xml"/>', "Network"),
        ('<xi:include href="types.xml" parse="text"/>', "parse mode"),
        ('<xi:include href="types.xml" xpointer="xpointer(/)"/>', "xpointer"),
        ('<xi:include/>', "missing href"),
    ],
)
def test_xinclude_failure_modes(
    tmp_path: Path, include: str, error: str
) -> None:
    (tmp_path / "types.xml").write_text(_types(), encoding="utf-8")
    schema = tmp_path / "schema.xml"
    schema.write_text(_root(include), encoding="utf-8")
    with pytest.raises((ValueError, FileNotFoundError), match=error):
        parse_schema(schema, xinclude=True)


def test_xinclude_cycle_is_rejected(tmp_path: Path) -> None:
    schema = tmp_path / "schema.xml"
    included = tmp_path / "included.xml"
    schema.write_text(_root('<xi:include href="included.xml"/>'), encoding="utf-8")
    included.write_text(
        f'<types xmlns:xi="{XI}"><xi:include href="schema.xml"/></types>',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Circular"):
        parse_schema(schema, xinclude=True)
