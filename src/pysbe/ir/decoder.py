"""Safe decoder for Java SBE Intermediate Representation files."""

from __future__ import annotations

import struct
from pathlib import Path

from pysbe.ir.model import (
    Encoding,
    IrSchema,
    IrToken,
    Presence,
    PrimitiveType,
    PrimitiveValue,
    Signal,
)

SIGNALS = {
    1: Signal.BEGIN_MESSAGE,
    2: Signal.END_MESSAGE,
    3: Signal.BEGIN_COMPOSITE,
    4: Signal.END_COMPOSITE,
    5: Signal.BEGIN_FIELD,
    6: Signal.END_FIELD,
    7: Signal.BEGIN_GROUP,
    8: Signal.END_GROUP,
    9: Signal.BEGIN_ENUM,
    10: Signal.VALID_VALUE,
    11: Signal.END_ENUM,
    12: Signal.BEGIN_SET,
    13: Signal.CHOICE,
    14: Signal.END_SET,
    15: Signal.BEGIN_VAR_DATA,
    16: Signal.END_VAR_DATA,
    17: Signal.ENCODING,
}
PRIMITIVES = {
    0: PrimitiveType.NONE,
    1: PrimitiveType.CHAR,
    2: PrimitiveType.INT8,
    3: PrimitiveType.INT16,
    4: PrimitiveType.INT32,
    5: PrimitiveType.INT64,
    6: PrimitiveType.UINT8,
    7: PrimitiveType.UINT16,
    8: PrimitiveType.UINT32,
    9: PrimitiveType.UINT64,
    10: PrimitiveType.FLOAT,
    11: PrimitiveType.DOUBLE,
}
PRESENCES = {0: Presence.REQUIRED, 1: Presence.OPTIONAL, 2: Presence.CONSTANT}
VALUE_FORMATS = {
    PrimitiveType.INT8: "<b",
    PrimitiveType.INT16: "<h",
    PrimitiveType.INT32: "<i",
    PrimitiveType.INT64: "<q",
    PrimitiveType.UINT8: "<B",
    PrimitiveType.UINT16: "<H",
    PrimitiveType.UINT32: "<I",
    PrimitiveType.UINT64: "<Q",
    PrimitiveType.FLOAT: "<f",
    PrimitiveType.DOUBLE: "<d",
}
BEGIN_END = {
    Signal.BEGIN_MESSAGE: Signal.END_MESSAGE,
    Signal.BEGIN_COMPOSITE: Signal.END_COMPOSITE,
    Signal.BEGIN_FIELD: Signal.END_FIELD,
    Signal.BEGIN_GROUP: Signal.END_GROUP,
    Signal.BEGIN_ENUM: Signal.END_ENUM,
    Signal.BEGIN_SET: Signal.END_SET,
    Signal.BEGIN_VAR_DATA: Signal.END_VAR_DATA,
}


class IrDecodeError(ValueError):
    """Raised for unsupported, malformed, or truncated Java IR input."""


class _Reader:
    def __init__(self, data: bytes | bytearray | memoryview) -> None:
        self.data = memoryview(data).cast("B")
        self.offset = 0

    def remaining(self) -> int:
        return len(self.data) - self.offset

    def unpack(self, format_: str, label: str) -> int:
        size = struct.calcsize(format_)
        if self.remaining() < size:
            raise IrDecodeError(
                f"truncated {label} at byte {self.offset}: need {size}, "
                f"have {self.remaining()}"
            )
        value = struct.unpack_from(format_, self.data, self.offset)[0]
        self.offset += size
        return int(value)

    def take_bytes(self, length: int, label: str) -> bytes:
        if length < 0 or self.remaining() < length:
            raise IrDecodeError(
                f"truncated {label} at byte {self.offset}: need {length}, "
                f"have {self.remaining()}"
            )
        start = self.offset
        self.offset += length
        return self.data[start : start + length].tobytes()

    def var_data(self, label: str) -> bytes:
        length = self.unpack("<H", f"{label} length")
        return self.take_bytes(length, label)


def _optional_text(value: bytes, label: str) -> str | None:
    if not value:
        return None
    try:
        return value.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise IrDecodeError(f"{label} is not valid UTF-8") from exc


def _text(value: bytes, label: str) -> str:
    return _optional_text(value, label) or ""


def _primitive_value(value: bytes, primitive_type: PrimitiveType) -> PrimitiveValue | None:
    if not value:
        return None
    if primitive_type == PrimitiveType.CHAR:
        decoded: int | float | bytes = value[0] if len(value) == 1 else value
    else:
        format_ = VALUE_FORMATS.get(primitive_type)
        if format_ is None:
            raise IrDecodeError(
                f"value bytes are present for unsupported primitive {primitive_type.value}"
            )
        size = struct.calcsize(format_)
        if len(value) != size:
            raise IrDecodeError(
                f"{primitive_type.value} value has length {len(value)}, expected {size}"
            )
        decoded = struct.unpack(format_, value)[0]
    return PrimitiveValue(
        value=decoded,
        size=len(value),
        character_encoding="US-ASCII" if primitive_type == PrimitiveType.CHAR else None,
    )


def _decode_token(reader: _Reader) -> IrToken:
    token_offset = reader.unpack("<i", "token offset")
    token_size = reader.unpack("<i", "token size")
    field_id = reader.unpack("<i", "field id")
    version = reader.unpack("<i", "token version")
    component_count = reader.unpack("<i", "component token count")
    signal_code = reader.unpack("<B", "signal")
    primitive_code = reader.unpack("<B", "primitive type")
    byte_order_code = reader.unpack("<B", "byte order")
    presence_code = reader.unpack("<B", "presence")
    deprecated = reader.unpack("<i", "deprecated")
    try:
        signal = SIGNALS[signal_code]
        primitive_type = PRIMITIVES[primitive_code]
        presence = PRESENCES[presence_code]
    except KeyError as exc:
        raise IrDecodeError(f"unknown IR enum code {exc.args[0]}") from exc
    if byte_order_code not in {0, 1}:
        raise IrDecodeError(f"unknown byte-order code {byte_order_code}")
    if token_size < -1 or token_offset < -1 or component_count < 1:
        raise IrDecodeError("invalid token size, offset, or component count")

    name = _text(reader.var_data("name"), "name")
    const_value = reader.var_data("constValue")
    min_value = reader.var_data("minValue")
    max_value = reader.var_data("maxValue")
    null_value = reader.var_data("nullValue")
    character_encoding = _optional_text(
        reader.var_data("characterEncoding"), "characterEncoding"
    )
    epoch = _optional_text(reader.var_data("epoch"), "epoch")
    time_unit = _optional_text(reader.var_data("timeUnit"), "timeUnit")
    semantic_type = _optional_text(reader.var_data("semanticType"), "semanticType")
    description = _text(reader.var_data("description"), "description")
    referenced_name = _optional_text(
        reader.var_data("referencedName"), "referencedName"
    )
    package_name = _optional_text(reader.var_data("packageName"), "packageName")
    encoding = Encoding(
        primitive_type=primitive_type,
        presence=presence,
        byte_order="bigEndian" if byte_order_code == 1 else "littleEndian",
        semantic_type=semantic_type,
        min_value=_primitive_value(min_value, primitive_type),
        max_value=_primitive_value(max_value, primitive_type),
        null_value=_primitive_value(null_value, primitive_type),
        const_value=_primitive_value(const_value, primitive_type),
        character_encoding=character_encoding,
        epoch=epoch,
        time_unit=time_unit,
    )
    return IrToken(
        signal=signal,
        name=name,
        id=field_id,
        version=version,
        offset=token_offset,
        encoded_length=token_size,
        component_token_count=component_count,
        referenced_name=referenced_name,
        description=description,
        package_name=package_name,
        deprecated=deprecated,
        encoding=encoding,
    )


def _validate_tokens(tokens: list[IrToken]) -> None:
    stack: list[tuple[Signal, str, int]] = []
    for index, token in enumerate(tokens):
        if token.signal in BEGIN_END:
            stack.append((token.signal, token.name, index))
        elif token.signal in BEGIN_END.values():
            if not stack:
                raise IrDecodeError(f"unmatched {token.signal.value} at token {index}")
            begin, name, begin_index = stack.pop()
            if token.signal != BEGIN_END[begin] or token.name != name:
                raise IrDecodeError(
                    f"mismatched token pair {begin.value}/{token.signal.value} "
                    f"at token {index}"
                )
            actual_count = index - begin_index + 1
            if tokens[begin_index].component_token_count != actual_count:
                raise IrDecodeError(
                    f"component count mismatch at token {begin_index}: "
                    f"{tokens[begin_index].component_token_count} != {actual_count}"
                )
    if stack:
        raise IrDecodeError(f"unterminated token component {stack[-1][0].value}")


def _capture_types(tokens: list[IrToken], output: dict[str, list[IrToken]]) -> None:
    for index, token in enumerate(tokens):
        if token.signal not in {
            Signal.BEGIN_COMPOSITE,
            Signal.BEGIN_ENUM,
            Signal.BEGIN_SET,
        }:
            continue
        count = token.component_token_count
        if index + count > len(tokens):
            raise IrDecodeError(f"type component at token {index} exceeds token stream")
        type_name = token.referenced_name or token.name
        candidate = tokens[index : index + count]
        existing = output.get(type_name)
        if existing is None or existing[0].version > token.version:
            output[type_name] = candidate


def decode_ir(source: str | Path | bytes | bytearray | memoryview) -> IrSchema:
    """Decode a Java ``.sbeir`` file or bytes into :class:`IrSchema`."""

    data: bytes | bytearray | memoryview
    if isinstance(source, (str, Path)):
        data = Path(source).read_bytes()
    else:
        data = source
    reader = _Reader(data)
    ir_id = reader.unpack("<i", "IR id")
    ir_version = reader.unpack("<i", "IR version")
    schema_version = reader.unpack("<i", "schema version")
    if ir_version != 0:
        raise IrDecodeError(f"unknown IR version: {ir_version}")
    package_name = _text(reader.var_data("packageName"), "packageName")
    namespace_name = _optional_text(
        reader.var_data("namespaceName"), "namespaceName"
    )
    semantic_version = _text(
        reader.var_data("semanticVersion"), "semanticVersion"
    )

    tokens: list[IrToken] = []
    while reader.remaining():
        tokens.append(_decode_token(reader))
    _validate_tokens(tokens)
    if not tokens or tokens[0].signal != Signal.BEGIN_COMPOSITE:
        raise IrDecodeError("IR token stream does not begin with the header composite")
    header_count = tokens[0].component_token_count
    header_tokens = tokens[:header_count]
    messages_by_id: dict[int, list[IrToken]] = {}
    index = header_count
    while index < len(tokens):
        token = tokens[index]
        if token.signal != Signal.BEGIN_MESSAGE:
            raise IrDecodeError(f"expected BEGIN_MESSAGE at token {index}")
        count = token.component_token_count
        message_tokens = tokens[index : index + count]
        if len(message_tokens) != count:
            raise IrDecodeError(f"message at token {index} exceeds token stream")
        if token.id in messages_by_id:
            raise IrDecodeError(f"duplicate message id {token.id}")
        messages_by_id[token.id] = message_tokens
        index += count

    types_by_name: dict[str, list[IrToken]] = {}
    _capture_types(header_tokens, types_by_name)
    for message_tokens in messages_by_id.values():
        _capture_types(message_tokens, types_by_name)
    byte_order = next(
        (
            token.encoding.byte_order
            for token in tokens
            if token.signal == Signal.ENCODING
        ),
        "littleEndian",
    )
    namespace_source = namespace_name or package_name
    return IrSchema(
        package_name=package_name,
        namespace_name=namespace_name,
        id=ir_id,
        version=schema_version,
        semantic_version=semantic_version,
        byte_order=byte_order,
        header_tokens=header_tokens,
        messages_by_id=messages_by_id,
        types_by_name=types_by_name,
        namespaces=tuple(namespace_source.split(".")) if namespace_source else (),
    )
