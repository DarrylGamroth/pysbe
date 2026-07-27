"""Validated code-generation views reconstructed exclusively from canonical IR."""

from __future__ import annotations

from dataclasses import dataclass, field

from pysbe.ir.model import IrSchema, IrToken, Presence, PrimitiveValue, Signal

PRIMITIVES = {
    "char",
    "int8",
    "int16",
    "int32",
    "int64",
    "uint8",
    "uint16",
    "uint32",
    "uint64",
    "float",
    "double",
}
PRIMITIVE_SIZE = {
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


@dataclass(frozen=True)
class TypeRef:
    name: str
    type_name: str
    length: int = 1
    offset: int = -1
    since_version: int = 0
    deprecated: int = 0
    description: str = ""
    semantic_type: str | None = None


@dataclass(frozen=True)
class EnumValueDef:
    name: str
    value: int
    description: str = ""
    since_version: int = 0
    deprecated: int = 0


@dataclass(frozen=True)
class SetChoiceDef:
    name: str
    bit: int
    description: str = ""
    since_version: int = 0
    deprecated: int = 0


@dataclass(frozen=True)
class TypeDef:
    name: str
    kind: str
    primitive_type: str | None = None
    length: int = 1
    since_version: int = 0
    presence: str = "required"
    null_value: str | None = None
    min_value: str | None = None
    max_value: str | None = None
    const_value: str | None = None
    description: str = ""
    semantic_type: str | None = None
    character_encoding: str | None = None
    offset: int = -1
    deprecated: int = 0
    package_name: str | None = None
    referenced_name: str | None = None
    value_ref: str | None = None
    members: tuple[TypeRef, ...] = ()
    enum_values: tuple[EnumValueDef, ...] = ()
    set_choices: tuple[SetChoiceDef, ...] = ()


@dataclass(frozen=True)
class FieldDef:
    name: str
    id: int
    kind: str
    type_name: str | None = None
    since_version: int = 0
    presence: str | None = None
    null_value: str | None = None
    min_value: str | None = None
    max_value: str | None = None
    const_value: str | None = None
    value_ref: str | None = None
    offset: int = -1
    computed_offset: int = 0
    block_length: int = 0
    computed_block_length: int = 0
    description: str = ""
    semantic_type: str | None = None
    epoch: str | None = None
    time_unit: str | None = None
    deprecated: int = 0
    children: tuple[FieldDef, ...] = ()


@dataclass(frozen=True)
class MessageDef:
    name: str
    id: int
    block_length: int
    fields: tuple[FieldDef, ...]
    computed_block_length: int = 0
    description: str = ""
    since_version: int = 0
    semantic_type: str | None = None
    deprecated: int = 0


@dataclass(frozen=True)
class SchemaView:
    package_name: str
    id: int
    version: int
    byte_order: str
    header_type: str
    types_by_name: dict[str, TypeDef] = field(default_factory=dict)
    messages: tuple[MessageDef, ...] = ()


def _text(value: PrimitiveValue | None) -> str | None:
    if value is None:
        return None
    if isinstance(value.value, bytes):
        return value.value.rstrip(b"\0").decode(
            value.character_encoding or "US-ASCII"
        )
    return str(value.value)


def _presence(value: Presence) -> str:
    return value.value.lower()


def _primitive_type(token: IrToken, name: str) -> TypeDef:
    primitive = token.encoding.primitive_type.value
    encoded_length = token.encoded_length
    if encoded_length == -1:
        length = 0
    elif encoded_length == 0:
        length = (
            token.encoding.const_value.size // PRIMITIVE_SIZE[primitive]
            if token.encoding.const_value is not None
            else 1
        )
    else:
        length = encoded_length // PRIMITIVE_SIZE[primitive]
    return TypeDef(
        name=name,
        kind="primitive" if name in PRIMITIVES else "type",
        primitive_type=primitive,
        length=length,
        since_version=token.version,
        presence=_presence(token.encoding.presence),
        null_value=_text(token.encoding.null_value),
        min_value=_text(token.encoding.min_value),
        max_value=_text(token.encoding.max_value),
        const_value=_text(token.encoding.const_value),
        description=token.description,
        semantic_type=token.encoding.semantic_type,
        character_encoding=token.encoding.character_encoding,
        deprecated=token.deprecated,
        package_name=token.package_name,
        referenced_name=token.referenced_name,
    )


def _component_end(tokens: list[IrToken], index: int) -> int:
    count = tokens[index].component_token_count
    if count < 1 or index + count > len(tokens):
        raise ValueError(f"invalid component count at IR token {index}")
    return index + count


def _register_type(
    tokens: list[IrToken],
    index: int,
    types: dict[str, TypeDef],
    *,
    definition_name: str | None = None,
) -> str:
    token = tokens[index]
    name = definition_name or token.referenced_name or token.name
    if token.signal == Signal.ENCODING:
        candidate = _primitive_type(token, name)
        types.setdefault(name, candidate)
        return name
    if token.signal in {Signal.BEGIN_ENUM, Signal.BEGIN_SET}:
        end = _component_end(tokens, index)
        members = tokens[index + 1 : end - 1]
        if token.signal == Signal.BEGIN_ENUM:
            values = tuple(
                EnumValueDef(
                    member.name,
                    int(member.encoding.const_value.value),
                    member.description,
                    member.version,
                    member.deprecated,
                )
                for member in members
                if member.signal == Signal.VALID_VALUE
                and member.encoding.const_value is not None
            )
            candidate = TypeDef(
                name=name,
                kind="enum",
                primitive_type=token.encoding.primitive_type.value,
                since_version=token.version,
                null_value=_text(token.encoding.null_value),
                description=token.description,
                semantic_type=token.encoding.semantic_type,
                deprecated=token.deprecated,
                package_name=token.package_name,
                enum_values=values,
            )
        else:
            choices = tuple(
                SetChoiceDef(
                    member.name,
                    int(member.encoding.const_value.value),
                    member.description,
                    member.version,
                    member.deprecated,
                )
                for member in members
                if member.signal == Signal.CHOICE
                and member.encoding.const_value is not None
            )
            candidate = TypeDef(
                name=name,
                kind="set",
                primitive_type=token.encoding.primitive_type.value,
                since_version=token.version,
                description=token.description,
                semantic_type=token.encoding.semantic_type,
                deprecated=token.deprecated,
                package_name=token.package_name,
                set_choices=choices,
            )
        types.setdefault(name, candidate)
        return name
    if token.signal != Signal.BEGIN_COMPOSITE:
        raise ValueError(f"IR token {index} does not begin a type component")

    end = _component_end(tokens, index)
    child_refs: list[TypeRef] = []
    child_index = index + 1
    while child_index < end - 1:
        child = tokens[child_index]
        if child.signal not in {
            Signal.ENCODING,
            Signal.BEGIN_ENUM,
            Signal.BEGIN_SET,
            Signal.BEGIN_COMPOSITE,
        }:
            raise ValueError(
                f"unexpected {child.signal.value} in composite {token.name!r}"
            )
        child_name = (
            child.referenced_name
            or (
                child.name
                if child.name in PRIMITIVES
                else f"{name}.{child.name}"
            )
        )
        _register_type(
            tokens,
            child_index,
            types,
            definition_name=child_name,
        )
        child_refs.append(
            TypeRef(
                name=child.name,
                type_name=child_name,
                offset=child.offset,
                since_version=child.version,
                deprecated=child.deprecated,
                description=child.description,
                semantic_type=child.encoding.semantic_type,
            )
        )
        child_index = (
            child_index + 1
            if child.signal == Signal.ENCODING
            else _component_end(tokens, child_index)
        )
    types.setdefault(
        name,
        TypeDef(
            name=name,
            kind="composite",
            since_version=token.version,
            description=token.description,
            semantic_type=token.encoding.semantic_type,
            deprecated=token.deprecated,
            package_name=token.package_name,
            members=tuple(child_refs),
        ),
    )
    return name


def _field_type_name(
    tokens: list[IrToken], index: int, types: dict[str, TypeDef]
) -> str:
    token = tokens[index]
    name = token.referenced_name or token.name
    _register_type(tokens, index, types, definition_name=name)
    return name


def _fields(
    tokens: list[IrToken],
    start: int,
    end: int,
    types: dict[str, TypeDef],
) -> tuple[FieldDef, ...]:
    result: list[FieldDef] = []
    index = start
    while index < end:
        begin = tokens[index]
        component_end = _component_end(tokens, index)
        if begin.signal == Signal.BEGIN_FIELD:
            type_token = tokens[index + 1]
            type_name = _field_type_name(tokens, index + 1, types)
            encoding = type_token.encoding
            result.append(
                FieldDef(
                    name=begin.name,
                    id=begin.id,
                    kind="field",
                    type_name=type_name,
                    since_version=begin.version,
                    presence=_presence(encoding.presence),
                    null_value=_text(encoding.null_value),
                    min_value=_text(encoding.min_value),
                    max_value=_text(encoding.max_value),
                    const_value=_text(encoding.const_value),
                    computed_offset=begin.offset,
                    computed_block_length=begin.encoded_length,
                    description=begin.description,
                    semantic_type=begin.encoding.semantic_type,
                    epoch=begin.encoding.epoch,
                    time_unit=begin.encoding.time_unit,
                    deprecated=begin.deprecated,
                )
            )
        elif begin.signal == Signal.BEGIN_GROUP:
            dimension_index = index + 1
            dimension_end = _component_end(tokens, dimension_index)
            type_name = _field_type_name(tokens, dimension_index, types)
            result.append(
                FieldDef(
                    name=begin.name,
                    id=begin.id,
                    kind="group",
                    type_name=type_name,
                    since_version=begin.version,
                    computed_offset=begin.offset,
                    block_length=begin.encoded_length,
                    computed_block_length=begin.encoded_length,
                    description=begin.description,
                    semantic_type=begin.encoding.semantic_type,
                    deprecated=begin.deprecated,
                    children=_fields(
                        tokens,
                        dimension_end,
                        component_end - 1,
                        types,
                    ),
                )
            )
        elif begin.signal == Signal.BEGIN_VAR_DATA:
            type_name = _field_type_name(tokens, index + 1, types)
            result.append(
                FieldDef(
                    name=begin.name,
                    id=begin.id,
                    kind="data",
                    type_name=type_name,
                    since_version=begin.version,
                    computed_offset=begin.offset,
                    description=begin.description,
                    semantic_type=begin.encoding.semantic_type,
                    deprecated=begin.deprecated,
                )
            )
        else:
            raise ValueError(f"unexpected {begin.signal.value} in message body")
        index = component_end
    return tuple(result)


def schema_view_from_ir(ir: IrSchema) -> SchemaView:
    """Validate and reconstruct the emitter view from canonical IR tokens."""

    if not ir.header_tokens or ir.header_tokens[0].signal != Signal.BEGIN_COMPOSITE:
        raise ValueError("IR header must begin with a composite")
    types: dict[str, TypeDef] = {
        name: TypeDef(name, "primitive", primitive_type=name)
        for name in sorted(PRIMITIVES)
    }
    header_type = _register_type(ir.header_tokens, 0, types)
    for name, tokens in sorted(ir.types_by_name.items()):
        if tokens:
            _register_type(tokens, 0, types, definition_name=name)

    messages: list[MessageDef] = []
    for message_id, tokens in sorted(ir.messages_by_id.items()):
        if (
            len(tokens) < 2
            or tokens[0].signal != Signal.BEGIN_MESSAGE
            or tokens[-1].signal != Signal.END_MESSAGE
        ):
            raise ValueError(f"message {message_id} has invalid boundary tokens")
        begin = tokens[0]
        messages.append(
            MessageDef(
                name=begin.name,
                id=begin.id,
                block_length=begin.encoded_length,
                computed_block_length=begin.encoded_length,
                fields=_fields(tokens, 1, len(tokens) - 1, types),
                description=begin.description,
                since_version=begin.version,
                semantic_type=begin.encoding.semantic_type,
                deprecated=begin.deprecated,
            )
        )
    return SchemaView(
        package_name=ir.package_name,
        id=ir.id,
        version=ir.version,
        byte_order=ir.byte_order,
        header_type=header_type,
        types_by_name=types,
        messages=tuple(messages),
    )
