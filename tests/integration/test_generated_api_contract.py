from __future__ import annotations

import importlib.util
from enum import IntEnum, IntFlag
from pathlib import Path
from types import ModuleType

import pytest

from pysbe import HeaderValidationError
from pysbe.generate import generate


def _load(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location("generated_contract", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _schema(tmp_path: Path) -> Path:
    path = tmp_path / "contract.xml"
    path.write_text(
        """
        <messageSchema package="contract" id="44" version="1">
          <types>
            <composite name="messageHeader">
              <type name="blockLength" primitiveType="uint16"/>
              <type name="templateId" primitiveType="uint16"/>
              <type name="schemaId" primitiveType="uint16"/>
              <type name="version" primitiveType="uint16"/>
            </composite>
            <composite name="groupSizeEncoding">
              <type name="blockLength" primitiveType="uint16"/>
              <type name="numInGroup" primitiveType="uint16"/>
            </composite>
            <composite name="VarString">
              <type name="length" primitiveType="uint16"/>
              <type name="varData" primitiveType="char" length="0"
                    characterEncoding="UTF-8"/>
            </composite>
            <enum name="Side" encodingType="uint8" description="Order direction.">
              <validValue name="Buy">1</validValue>
              <validValue name="Sell">2</validValue>
            </enum>
            <set name="Flags" encodingType="uint8" description="Order flags.">
              <choice name="Urgent">0</choice>
              <choice name="Hidden">2</choice>
            </set>
            <type name="Code" primitiveType="char" length="4"
                  characterEncoding="US-ASCII"/>
          </types>
          <message name="Order" id="7" description="An order message.">
            <field name="side" id="1" type="Side" description="Order side."/>
            <field name="flags" id="2" type="Flags"/>
            <field name="code" id="3" type="Code"/>
            <group name="items" id="4" description="Order items.">
              <field name="quantity" id="1" type="uint32"/>
            </group>
            <data name="text" id="5" type="VarString" description="Order text."/>
          </message>
        </messageSchema>
        """.strip(),
        encoding="utf-8",
    )
    return path


def test_generated_typed_values_raw_access_and_fluent_setters(tmp_path: Path) -> None:
    module = _load(generate(_schema(tmp_path), tmp_path).output_path)
    assert issubclass(module.Side, IntEnum)
    assert issubclass(module.Flags, IntFlag)

    buffer = bytearray(64)
    encoder = module.OrderEncoder.wrap_and_apply_header(buffer)
    assert encoder._fields is None
    fields = encoder.fields
    assert fields is encoder.fields
    fields.side = module.Side.BUY
    assert encoder.side() is module.Side.BUY
    assert encoder.side_set(module.Side.BUY) is encoder
    assert encoder.flags_set(module.Flags.URGENT | module.Flags.HIDDEN) is encoder
    assert encoder.code_set_str("AB") is encoder

    decoder = module.OrderDecoder.wrap(buffer)
    assert decoder._fields is None
    assert decoder.fields is decoder.fields
    assert decoder.fields.side is module.Side.BUY
    assert decoder.side() is module.Side.BUY
    assert decoder.side_raw() == 1
    assert decoder.flags() == module.Flags.URGENT | module.Flags.HIDDEN
    assert decoder.flags_raw() == 5
    assert decoder.code_as_str() == "AB"

    buffer[8] = 99
    assert decoder.side() == 99
    assert decoder.side_raw() == 99


def test_generated_header_and_text_validation(tmp_path: Path) -> None:
    module = _load(generate(_schema(tmp_path), tmp_path).output_path)
    buffer = bytearray(64)
    encoder = module.OrderEncoder.wrap_and_apply_header(buffer)

    with pytest.raises(UnicodeEncodeError):
        encoder.code_set_str("é")
    with pytest.raises(ValueError, match="exceeds fixed length"):
        encoder.code_set_str("ABCDE")
    with pytest.raises(ValueError, match="exactly 4"):
        encoder.code_set([1])

    buffer[2:4] = (99).to_bytes(2, "little")
    with pytest.raises(HeaderValidationError, match="template id"):
        module.OrderDecoder.wrap(buffer)

    buffer[2:4] = (7).to_bytes(2, "little")
    buffer[4:6] = (99).to_bytes(2, "little")
    with pytest.raises(HeaderValidationError, match="schema id"):
        module.OrderDecoder.wrap(buffer)

    # Headerless mode is explicit and does not inspect routing identity.
    module.OrderDecoder.wrap(
        buffer,
        8,
        with_header=False,
        acting_block_length=6,
        acting_version=1,
    )


def test_generated_header_failure_does_not_partially_mutate(tmp_path: Path) -> None:
    module = _load(generate(_schema(tmp_path), tmp_path).output_path)
    buffer = bytearray(b"\xA5" * 13)

    with pytest.raises(IndexError):
        module.OrderEncoder.wrap_and_apply_header(buffer)

    assert buffer == bytearray(b"\xA5" * 13)


def test_generated_docstrings_expose_schema_and_runtime_contracts(tmp_path: Path) -> None:
    module = _load(generate(_schema(tmp_path), tmp_path).output_path)

    assert "Schema ID 44; schema version 1" in module.__doc__
    assert "Order direction." in module.Side.__doc__
    assert "Encoded as `uint8`" in module.Flags.__doc__
    assert "Template ID 7; schema ID 44" in module.OrderEncoder.__doc__
    assert "Order side." in module.OrderDecoder.side.__doc__
    assert "SBE name `side`, id 1" in module.OrderDecoder.side.__doc__
    assert "otherwise `int`" in module.OrderDecoder.side.__doc__
    assert "zero-copy read-only NumPy view" in module.OrderDecoder.code.__doc__
    assert "shared message cursor" in module.OrderEncoder.items_begin.__doc__
    assert "reuses one mutable entry flyweight" in module.OrderItemsDecoder.__doc__
    assert "strict UTF-8 text" in module.OrderEncoder.text_set.__doc__
    assert "advance the shared cursor" in module.OrderDecoder.text.__doc__
