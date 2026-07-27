"""Generate Java-compatible SBE IR token streams from parsed XML schemas."""

from __future__ import annotations

import math
from dataclasses import replace

from pysbe.ir.model import (
    Encoding,
    IrSchema,
    IrToken,
    Presence,
    PrimitiveType,
    PrimitiveValue,
    Signal,
)
from pysbe.parser import FieldDef, SchemaDef, TypeDef, ValidationError

PRIMITIVE_SIZES = {
    "char": 1,
    "int8": 1,
    "uint8": 1,
    "int16": 2,
    "uint16": 2,
    "int32": 4,
    "uint32": 4,
    "float": 4,
    "int64": 8,
    "uint64": 8,
    "double": 8,
}
BEGIN_END = {
    Signal.BEGIN_MESSAGE: Signal.END_MESSAGE,
    Signal.BEGIN_FIELD: Signal.END_FIELD,
    Signal.BEGIN_GROUP: Signal.END_GROUP,
    Signal.BEGIN_VAR_DATA: Signal.END_VAR_DATA,
    Signal.BEGIN_COMPOSITE: Signal.END_COMPOSITE,
    Signal.BEGIN_ENUM: Signal.END_ENUM,
    Signal.BEGIN_SET: Signal.END_SET,
}
DEFAULT_LIMITS: dict[str, tuple[int | float, int | float, int | float]] = {
    "char": (32, 126, 0),
    "int8": (-127, 127, -128),
    "int16": (-32767, 32767, -32768),
    "int32": (-2147483647, 2147483647, -2147483648),
    "int64": (-9223372036854775807, 9223372036854775807, -9223372036854775808),
    "uint8": (0, 254, 255),
    "uint16": (0, 65534, 65535),
    "uint32": (0, 4294967294, 4294967295),
    "uint64": (0, 18446744073709551614, 18446744073709551615),
    "float": (-3.4028234663852886e38, 3.4028234663852886e38, math.nan),
    "double": (-1.7976931348623157e308, 1.7976931348623157e308, math.nan),
}


def _presence(value: str | None) -> Presence:
    if value == "optional":
        return Presence.OPTIONAL
    if value == "constant":
        return Presence.CONSTANT
    return Presence.REQUIRED


def _value(
    value: str | int | float | bytes | None,
    primitive: str,
    *,
    length: int = 1,
    character_encoding: str | None = None,
) -> PrimitiveValue | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        decoded: int | float | bytes = value
    elif primitive == "char":
        if isinstance(value, str):
            encoded = value.encode(character_encoding or "ascii")
            decoded = encoded[0] if length == 1 and len(encoded) == 1 else encoded
        else:
            decoded = int(value)
    elif primitive in {"float", "double"}:
        decoded = float(value)
    else:
        decoded = int(value, 0) if isinstance(value, str) else int(value)
    value_size = (
        len(decoded)
        if isinstance(decoded, bytes)
        else PRIMITIVE_SIZES[primitive]
    )
    return PrimitiveValue(
        value=decoded,
        size=value_size,
        character_encoding="US-ASCII" if primitive == "char" else None,
    )


def _value_ref(schema: SchemaDef, reference: str | None) -> int | None:
    if reference is None or "." not in reference:
        return None
    type_name, value_name = reference.split(".", 1)
    enum_type = schema.types_by_name.get(type_name)
    if enum_type is None or enum_type.kind != "enum":
        return None
    return next(
        (item.value for item in enum_type.enum_values if item.name == value_name),
        None,
    )


def _encoding(
    type_def: TypeDef | None,
    *,
    schema: SchemaDef,
    presence: str | None = None,
    field: FieldDef | None = None,
) -> Encoding:
    primitive_name = type_def.primitive_type if type_def is not None else None
    primitive = PrimitiveType.from_name(primitive_name)
    resolved_presence = presence or (
        type_def.presence if type_def is not None else "required"
    )
    semantic_type = (
        type_def.semantic_type
        if type_def is not None and type_def.semantic_type is not None
        else field.semantic_type if field is not None else None
    )
    if primitive_name is None:
        return Encoding(
            presence=_presence(resolved_presence),
            byte_order="littleEndian",
            semantic_type=semantic_type,
            epoch=field.epoch if field is not None else None,
            time_unit=field.time_unit if field is not None else None,
        )
    length = type_def.length if type_def is not None else 1
    character_encoding = type_def.character_encoding if type_def is not None else None
    if primitive_name == "char" and character_encoding is None:
        character_encoding = "US-ASCII"
    min_text = type_def.min_value if type_def is not None else None
    max_text = type_def.max_value if type_def is not None else None
    null_text = type_def.null_value if type_def is not None else None
    const_text: str | int | None = (
        field.const_value
        if field is not None and field.const_value is not None
        else type_def.const_value if type_def is not None else None
    )
    if const_text is None:
        const_text = _value_ref(
            schema,
            (
                field.value_ref
                if field is not None and field.value_ref is not None
                else type_def.value_ref if type_def is not None else None
            ),
        )
    resolved = _presence(resolved_presence)
    return Encoding(
        primitive_type=primitive,
        presence=resolved,
        byte_order=schema.byte_order,
        semantic_type=semantic_type,
        min_value=_value(
            min_text,
            primitive_name,
            length=length,
            character_encoding=character_encoding,
        )
        if resolved != Presence.CONSTANT
        else None,
        max_value=_value(
            max_text,
            primitive_name,
            length=length,
            character_encoding=character_encoding,
        )
        if resolved != Presence.CONSTANT
        else None,
        null_value=_value(
            null_text,
            primitive_name,
            length=length,
            character_encoding=character_encoding,
        )
        if resolved == Presence.OPTIONAL
        else None,
        const_value=_value(
            const_text,
            primitive_name,
            length=length,
            character_encoding=character_encoding,
        )
        if resolved == Presence.CONSTANT
        else None,
        character_encoding=character_encoding,
        epoch=field.epoch if field is not None else None,
        time_unit=field.time_unit if field is not None else None,
    )


def _type_length(
    schema: SchemaDef, type_name: str, active: set[str] | None = None
) -> int:
    type_def = schema.types_by_name[type_name]
    if type_def.presence == "constant":
        return 0
    if type_def.kind in {"primitive", "type"}:
        return PRIMITIVE_SIZES[type_def.primitive_type or ""] * type_def.length
    if type_def.kind in {"enum", "set"}:
        return PRIMITIVE_SIZES[type_def.primitive_type or ""]
    if type_def.kind != "composite":
        return 0
    active = set() if active is None else active
    if type_name in active:
        raise ValidationError(f"cyclic type reference detected for {type_name!r}")
    active.add(type_name)
    offset = 0
    for member in type_def.members:
        if member.offset >= 0:
            offset = member.offset
        offset += _type_length(schema, member.type_name, active) * member.length
    active.remove(type_name)
    return offset


def _update_component_counts(tokens: list[IrToken]) -> list[IrToken]:
    stack: list[tuple[int, Signal]] = []
    for index, token in enumerate(tokens):
        if token.signal in BEGIN_END:
            stack.append((index, token.signal))
        elif token.signal in BEGIN_END.values():
            if not stack:
                raise ValidationError(f"unmatched IR end signal {token.signal.value}")
            begin_index, begin_signal = stack.pop()
            if token.signal != BEGIN_END[begin_signal]:
                raise ValidationError("mismatched IR component signals")
            count = index - begin_index + 1
            tokens[begin_index] = replace(tokens[begin_index], component_token_count=count)
            tokens[index] = replace(token, component_token_count=count)
    if stack:
        raise ValidationError("unterminated IR component")
    return tokens


def _type_tokens(
    schema: SchemaDef,
    type_name: str,
    *,
    offset: int,
    field: FieldDef | None = None,
    display_name: str | None = None,
    referenced_name: str | None = None,
    active: set[str] | None = None,
    version_override: int | None = None,
    composite_member: bool = False,
    variable_data: bool = False,
) -> list[IrToken]:
    type_def = schema.types_by_name[type_name]
    name = display_name or type_def.name
    version = (
        version_override
        if version_override is not None
        else max(
            type_def.since_version,
            field.since_version if field is not None else 0,
        )
    )
    presence = (
        field.presence
        if field is not None
        and not composite_member
        and field.presence is not None
        and type_def.kind in {"primitive", "type"}
        else None
    )
    description = type_def.description
    deprecated = type_def.deprecated
    active = set() if active is None else active
    if type_name in active:
        raise ValidationError(f"cyclic type reference detected for {type_name!r}")

    if type_def.kind in {"primitive", "type"}:
        encoded_length = (
            0
            if (presence or type_def.presence) == "constant"
            else -1 if variable_data else _type_length(schema, type_name)
        )
        base_encoding = _encoding(
            type_def,
            schema=schema,
            presence=presence,
            field=None if composite_member else field,
        )
        semantic_type = None if composite_member else base_encoding.semantic_type
        return [
            IrToken(
                Signal.ENCODING,
                name,
                version=version,
                offset=offset,
                encoded_length=encoded_length,
                referenced_name=referenced_name or type_def.referenced_name,
                description=description,
                package_name=type_def.package_name,
                deprecated=deprecated,
                encoding=replace(base_encoding, semantic_type=semantic_type),
            )
        ]

    if type_def.kind in {"enum", "set"}:
        begin_signal = Signal.BEGIN_ENUM if type_def.kind == "enum" else Signal.BEGIN_SET
        end_signal = Signal.END_ENUM if type_def.kind == "enum" else Signal.END_SET
        member_signal = Signal.VALID_VALUE if type_def.kind == "enum" else Signal.CHOICE
        semantic_type = (
            type_def.semantic_type
            if type_def.semantic_type is not None
            else field.semantic_type if field is not None else None
        )
        encoding = Encoding(
            primitive_type=PrimitiveType.from_name(type_def.primitive_type),
            presence=Presence.REQUIRED,
            byte_order=(
                schema.byte_order
                if type_def.kind == "enum"
                else "littleEndian"
            ),
            semantic_type=semantic_type,
            null_value=(
                _value(
                    type_def.null_value
                    if type_def.null_value is not None
                    else DEFAULT_LIMITS[type_def.primitive_type or "uint8"][2],
                    type_def.primitive_type or "uint8",
                )
                if type_def.kind == "enum"
                else None
            ),
        )
        encoded_length = _type_length(schema, type_name)
        tokens = [
            IrToken(
                begin_signal,
                name,
                version=version,
                offset=offset,
                encoded_length=encoded_length,
                referenced_name=referenced_name or type_def.referenced_name,
                description=description,
                package_name=type_def.package_name,
                deprecated=deprecated,
                encoding=encoding,
            )
        ]
        if type_def.kind == "enum":
            values = [
                (
                    item.name,
                    item.value,
                    item.since_version,
                    item.description,
                    item.deprecated,
                )
                for item in type_def.enum_values
            ]
        else:
            values = [
                (
                    item.name,
                    item.bit,
                    item.since_version,
                    item.description,
                    item.deprecated,
                )
                for item in type_def.set_choices
            ]
        for member_name, numeric_value, member_version, member_description, deprecated in values:
            tokens.append(
                IrToken(
                    member_signal,
                    member_name,
                    version=member_version,
                    description=member_description,
                    deprecated=deprecated,
                    encoding=replace(
                        encoding,
                        presence=Presence.REQUIRED,
                        null_value=None,
                        const_value=_value(
                            numeric_value, type_def.primitive_type or "uint8"
                        ),
                        semantic_type=None,
                        byte_order=schema.byte_order,
                    ),
                )
            )
        tokens.append(
            IrToken(
                end_signal,
                name,
                version=version,
                offset=offset,
                encoded_length=encoded_length,
                referenced_name=referenced_name or type_def.referenced_name,
                description=description,
                package_name=type_def.package_name,
                deprecated=deprecated,
                encoding=encoding,
            )
        )
        return _update_component_counts(tokens)

    if type_def.kind != "composite":
        raise ValidationError(f"unsupported type kind {type_def.kind!r}")
    active.add(type_name)
    encoding = Encoding(
        semantic_type=(
            type_def.semantic_type
            if type_def.semantic_type is not None
            else field.semantic_type if field is not None else None
        ),
    )
    encoded_length = -1 if variable_data else _type_length(schema, type_name)
    tokens = [
        IrToken(
            Signal.BEGIN_COMPOSITE,
            name,
            version=version,
            offset=offset,
            encoded_length=encoded_length,
            referenced_name=referenced_name or type_def.referenced_name,
            description=description,
            package_name=type_def.package_name,
            deprecated=deprecated,
            encoding=encoding,
        )
    ]
    member_offset = 0
    for type_member in type_def.members:
        if type_member.offset >= 0:
            member_offset = type_member.offset
        inline_name = f"{type_def.name}.{type_member.name}"
        is_inline = type_member.type_name == inline_name
        member_def = schema.types_by_name[type_member.type_name]
        member_version = (
            max(field.since_version, type_def.since_version)
            if field is not None and member_def.kind in {"primitive", "type"}
            else max(
                member_def.since_version,
                type_member.since_version,
                field.since_version if field is not None else 0,
            )
        )
        tokens.extend(
            _type_tokens(
                schema,
                type_member.type_name,
                offset=member_offset,
                display_name=type_member.name,
                referenced_name=None if is_inline else type_member.type_name,
                active=active,
                field=field,
                version_override=member_version,
                composite_member=True,
                variable_data=variable_data and type_member.name == "varData",
            )
        )
        member_offset += (
            _type_length(schema, type_member.type_name) * type_member.length
        )
    active.remove(type_name)
    tokens.append(
        IrToken(
            Signal.END_COMPOSITE,
            name,
            version=version,
            offset=offset,
            encoded_length=encoded_length,
            referenced_name=referenced_name or type_def.referenced_name,
            description=description,
            package_name=type_def.package_name,
            deprecated=deprecated,
            encoding=encoding,
        )
    )
    return _update_component_counts(tokens)


def _field_signal(
    schema: SchemaDef, field: FieldDef, signal: Signal, *, type_version: int = 0
) -> IrToken:
    type_def = (
        schema.types_by_name.get(field.type_name) if field.type_name is not None else None
    )
    presence = field.presence or (type_def.presence if type_def is not None else "required")
    const_value = None
    primitive = PrimitiveType.NONE
    if presence == "constant" and field.value_ref is not None:
        const_value = PrimitiveValue(
            field.value_ref.encode("ascii"), len(field.value_ref), "US-ASCII"
        )
        primitive = PrimitiveType.CHAR
    return IrToken(
        signal,
        field.name,
        id=field.id,
        version=max(field.since_version, type_version),
        offset=field.computed_offset,
        encoded_length=field.computed_block_length,
        description=field.description,
        deprecated=field.deprecated,
        encoding=Encoding(
            primitive_type=primitive,
            presence=_presence(presence),
            byte_order="littleEndian",
            semantic_type=field.semantic_type,
            const_value=const_value,
            epoch=field.epoch,
            time_unit=field.time_unit,
        ),
    )


def _field_tokens(schema: SchemaDef, field: FieldDef) -> list[IrToken]:
    if field.kind == "group":
        tokens = [_field_signal(schema, field, Signal.BEGIN_GROUP)]
        if field.type_name is None:
            raise ValidationError(f"group {field.name!r} has no dimension type")
        tokens.extend(
            _type_tokens(
                schema,
                field.type_name,
                offset=0,
                field=field,
            )
        )
        for child in field.children:
            tokens.extend(_field_tokens(schema, child))
        tokens.append(_field_signal(schema, field, Signal.END_GROUP))
        return tokens
    if field.kind == "data":
        tokens = [_field_signal(schema, field, Signal.BEGIN_VAR_DATA)]
        if field.type_name is None:
            raise ValidationError(f"data field {field.name!r} has no type")
        tokens.extend(
            _type_tokens(
                schema,
                field.type_name,
                offset=field.computed_offset,
                field=field,
                variable_data=True,
            )
        )
        tokens.append(_field_signal(schema, field, Signal.END_VAR_DATA))
        return tokens
    if field.type_name is None:
        raise ValidationError(f"field {field.name!r} has no type")
    type_def = schema.types_by_name[field.type_name]
    tokens = [
        _field_signal(
            schema, field, Signal.BEGIN_FIELD, type_version=type_def.since_version
        )
    ]
    tokens.extend(
        _type_tokens(
            schema,
            field.type_name,
            offset=field.computed_offset,
            field=field,
        )
    )
    tokens.append(
        _field_signal(schema, field, Signal.END_FIELD, type_version=type_def.since_version)
    )
    return tokens


def _capture_types(tokens: list[IrToken], output: dict[str, list[IrToken]]) -> None:
    for index, token in enumerate(tokens):
        if token.signal not in {
            Signal.BEGIN_COMPOSITE,
            Signal.BEGIN_ENUM,
            Signal.BEGIN_SET,
        }:
            continue
        count = token.component_token_count
        name = token.referenced_name or token.name
        candidate = [replace(item) for item in tokens[index : index + count]]
        existing = output.get(name)
        if existing is None or existing[0].version > token.version:
            output[name] = candidate


def generate_ir(schema: SchemaDef) -> IrSchema:
    """Generate a complete SBE IR from a parsed schema."""

    if schema.header_type not in schema.types_by_name:
        raise ValidationError(f"header type {schema.header_type!r} is unavailable")
    header_tokens = _update_component_counts(
        _type_tokens(schema, schema.header_type, offset=0)
    )
    messages_by_id: dict[int, list[IrToken]] = {}
    for message in schema.messages:
        encoded_length = max(message.block_length, message.computed_block_length)
        begin = IrToken(
            Signal.BEGIN_MESSAGE,
            message.name,
            id=message.id,
            version=message.since_version,
            encoded_length=encoded_length,
            description=message.description,
            deprecated=message.deprecated,
            encoding=Encoding(
                byte_order="littleEndian", semantic_type=message.semantic_type
            ),
        )
        tokens = [begin]
        for field in message.fields:
            tokens.extend(_field_tokens(schema, field))
        tokens.append(replace(begin, signal=Signal.END_MESSAGE))
        messages_by_id[message.id] = _update_component_counts(tokens)

    types_by_name: dict[str, list[IrToken]] = {}
    _capture_types(header_tokens, types_by_name)
    for tokens in messages_by_id.values():
        _capture_types(tokens, types_by_name)
    namespace_source = schema.namespace_name or schema.package_name
    return IrSchema(
        package_name=schema.package_name,
        namespace_name=schema.namespace_name,
        id=schema.id,
        version=schema.version,
        semantic_version=schema.semantic_version,
        description=schema.description,
        byte_order=schema.byte_order,
        header_tokens=header_tokens,
        messages_by_id=messages_by_id,
        types_by_name=types_by_name,
        namespaces=tuple(namespace_source.split(".")) if namespace_source else (),
    )
