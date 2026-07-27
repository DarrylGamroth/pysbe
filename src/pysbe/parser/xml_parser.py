"""Schema XML parser and Phase 1 validation."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field, replace
from pathlib import Path
from urllib.parse import urlparse

from pysbe.parser.validation import ValidationContext, ValidationOptions

PRIMITIVE_TYPE_NAMES = {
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

BYTE_ORDERS = {"littleEndian", "bigEndian"}
XINCLUDE = "{http://www.w3.org/2001/XInclude}include"


def _tag_name(tag: str) -> str:
    return tag.split("}")[-1]


def _required_attrib(node: ET.Element, name: str, context: ValidationContext, path: str) -> str:
    value = node.attrib.get(name)
    if value is None or value == "":
        context.error(f"{path} missing required attribute {name!r}")
    assert value is not None
    return value


def _int_attrib(
    node: ET.Element,
    name: str,
    default: int,
    context: ValidationContext,
    path: str,
) -> int:
    value = node.attrib.get(name)
    if value is None:
        return default
    try:
        return int(value)
    except ValueError as exc:
        context.error(f"{path}.{name} must be an integer, got {value!r}")
        raise RuntimeError("unreachable") from exc


@dataclass(frozen=True)
class TypeRef:
    """Reference to a type used by a field or composite member."""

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
    """Enum valid value entry."""

    name: str
    value: int
    description: str = ""
    since_version: int = 0
    deprecated: int = 0


@dataclass(frozen=True)
class SetChoiceDef:
    """Bitset choice entry."""

    name: str
    bit: int
    description: str = ""
    since_version: int = 0
    deprecated: int = 0


@dataclass(frozen=True)
class TypeDef:
    """Parsed schema type definition."""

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
    """Parsed field/group/data definition."""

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
    """Parsed message definition."""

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
class SchemaDef:
    """Parsed schema model used by subsequent IR/codegen phases."""

    package_name: str
    id: int
    version: int
    byte_order: str
    header_type: str
    types_by_name: dict[str, TypeDef] = field(default_factory=dict)
    messages: tuple[MessageDef, ...] = ()
    warnings: tuple[str, ...] = ()
    description: str = ""
    semantic_version: str = ""
    namespace_name: str | None = None


def _expand_xincludes(
    node: ET.Element, *, base_dir: Path, include_stack: set[Path]
) -> None:
    children = list(node)
    for index, child in enumerate(children):
        if child.tag != XINCLUDE:
            _expand_xincludes(child, base_dir=base_dir, include_stack=include_stack)
            continue
        href = child.attrib.get("href")
        if not href:
            raise ValueError("XInclude element is missing href")
        if child.attrib.get("parse", "xml") != "xml":
            raise ValueError(f"Unsupported XInclude parse mode: {child.attrib['parse']}")
        if "xpointer" in child.attrib:
            raise ValueError("XInclude xpointer is not supported")
        parsed_href = urlparse(href)
        if parsed_href.scheme or parsed_href.netloc:
            raise ValueError(f"Network XInclude is not supported: {href}")
        included_path = (base_dir / href).resolve()
        if included_path in include_stack:
            raise ValueError(f"Circular XInclude: {included_path}")
        if not included_path.is_file():
            raise FileNotFoundError(f"XInclude file not found: {included_path}")
        include_stack.add(included_path)
        try:
            included_root = ET.parse(included_path).getroot()
            _expand_xincludes(
                included_root,
                base_dir=included_path.parent,
                include_stack=include_stack,
            )
        except ET.ParseError as exc:
            raise ValueError(f"Invalid XML in XInclude {included_path}: {exc}") from exc
        finally:
            include_stack.remove(included_path)
        included_root.tail = child.tail
        node.remove(child)
        node.insert(index, included_root)


def _parse_composite_members(
    node: ET.Element,
    *,
    owner_type_name: str,
    types_by_name: dict[str, TypeDef],
    context: ValidationContext,
    path: str,
) -> tuple[TypeRef, ...]:
    members: list[TypeRef] = []
    names_seen: set[str] = set()
    for member in node:
        member_tag = _tag_name(member.tag)
        if member_tag in {"data", "group"}:
            context.error(f"{path} member kind {member_tag!r} is not valid within composite")
        if member_tag not in {"type", "enum", "set", "composite", "ref"}:
            continue

        member_name = _required_attrib(member, "name", context, path)
        context.validate_symbolic_name(member_name, "composite member")
        context.validate_identifier(member_name, "composite member")
        if member_name in names_seen:
            context.error(f"{path} contains duplicate member name {member_name!r}")
        names_seen.add(member_name)

        member_path = f"{path}.{member_name}"
        member_length = _int_attrib(member, "length", 1, context, member_path)
        if member_length < 0:
            context.error(f"{member_path}.length must be >= 0")
        member_offset = _int_attrib(member, "offset", -1, context, member_path)
        if member_offset < -1:
            context.error(f"{member_path}.offset must be >= 0 when present")

        if member_tag == "ref":
            referenced_type = _required_attrib(member, "type", context, member_path)
            members.append(
                TypeRef(
                    name=member_name,
                    type_name=referenced_type,
                    length=member_length,
                    offset=member_offset,
                    since_version=_int_attrib(
                        member, "sinceVersion", 0, context, member_path
                    ),
                    deprecated=_int_attrib(
                        member, "deprecated", 0, context, member_path
                    ),
                    description=member.attrib.get("description", ""),
                    semantic_type=member.attrib.get("semanticType"),
                )
            )
            continue

        synthetic_type_name = f"{owner_type_name}.{member_name}"
        if synthetic_type_name in types_by_name:
            context.error(
                f"{member_path} resolves to duplicate synthetic type {synthetic_type_name!r}"
            )

        if member_tag == "type":
            primitive_type = _required_attrib(member, "primitiveType", context, member_path)
            if primitive_type not in PRIMITIVE_TYPE_NAMES:
                context.error(f"{member_path} uses unknown primitiveType {primitive_type!r}")
            inline_length = _int_attrib(member, "length", 1, context, member_path)
            if inline_length < 0:
                context.error(f"{member_path}.length must be >= 0")
            presence = member.attrib.get("presence", "required")
            if presence not in {"required", "optional", "constant"}:
                context.error(f"{member_path}.presence must be required/optional/constant")
            types_by_name[synthetic_type_name] = TypeDef(
                name=synthetic_type_name,
                kind="type",
                primitive_type=primitive_type,
                length=inline_length,
                since_version=_int_attrib(member, "sinceVersion", 0, context, member_path),
                presence=presence,
                null_value=member.attrib.get("nullValue"),
                min_value=member.attrib.get("minValue"),
                max_value=member.attrib.get("maxValue"),
                const_value=member.attrib.get("value")
                or ((member.text or "").strip() or None),
                description=member.attrib.get("description", ""),
                semantic_type=member.attrib.get("semanticType"),
                character_encoding=member.attrib.get("characterEncoding"),
                offset=member_offset,
                deprecated=_int_attrib(member, "deprecated", 0, context, member_path),
                value_ref=member.attrib.get("valueRef"),
            )
            members.append(
                TypeRef(
                    name=member_name,
                    type_name=synthetic_type_name,
                    length=1,
                    offset=member_offset,
                    since_version=_int_attrib(
                        member, "sinceVersion", 0, context, member_path
                    ),
                    deprecated=_int_attrib(
                        member, "deprecated", 0, context, member_path
                    ),
                    description=member.attrib.get("description", ""),
                    semantic_type=member.attrib.get("semanticType"),
                )
            )
            continue

        if member_tag == "enum":
            encoding_type = _required_attrib(member, "encodingType", context, member_path)
            primitive_type, encoded_type = _resolve_encoding_primitive(
                encoding_type, types_by_name, context, member_path
            )
            types_by_name[synthetic_type_name] = TypeDef(
                name=synthetic_type_name,
                kind="enum",
                primitive_type=primitive_type,
                enum_values=_parse_enum_values(
                    member, context, member_path, primitive_type=primitive_type
                ),
                since_version=_int_attrib(member, "sinceVersion", 0, context, member_path),
                presence=member.attrib.get("presence", "required"),
                null_value=member.attrib.get(
                    "nullValue", encoded_type.null_value if encoded_type is not None else None
                ),
                description=member.attrib.get("description", ""),
                semantic_type=member.attrib.get("semanticType"),
                offset=member_offset,
                deprecated=_int_attrib(member, "deprecated", 0, context, member_path),
            )
            members.append(
                TypeRef(
                    name=member_name,
                    type_name=synthetic_type_name,
                    length=member_length,
                    offset=member_offset,
                    since_version=_int_attrib(
                        member, "sinceVersion", 0, context, member_path
                    ),
                    deprecated=_int_attrib(
                        member, "deprecated", 0, context, member_path
                    ),
                    description=member.attrib.get("description", ""),
                    semantic_type=member.attrib.get("semanticType"),
                )
            )
            continue

        if member_tag == "set":
            encoding_type = _required_attrib(member, "encodingType", context, member_path)
            primitive_type, _encoded_type = _resolve_encoding_primitive(
                encoding_type, types_by_name, context, member_path
            )
            types_by_name[synthetic_type_name] = TypeDef(
                name=synthetic_type_name,
                kind="set",
                primitive_type=primitive_type,
                set_choices=_parse_set_choices(member, context, member_path),
                since_version=_int_attrib(member, "sinceVersion", 0, context, member_path),
                description=member.attrib.get("description", ""),
                semantic_type=member.attrib.get("semanticType"),
                offset=member_offset,
                deprecated=_int_attrib(member, "deprecated", 0, context, member_path),
            )
            members.append(
                TypeRef(
                    name=member_name,
                    type_name=synthetic_type_name,
                    length=member_length,
                    offset=member_offset,
                    since_version=_int_attrib(
                        member, "sinceVersion", 0, context, member_path
                    ),
                    deprecated=_int_attrib(
                        member, "deprecated", 0, context, member_path
                    ),
                    description=member.attrib.get("description", ""),
                    semantic_type=member.attrib.get("semanticType"),
                )
            )
            continue

        # inline composite
        types_by_name[synthetic_type_name] = TypeDef(
            name=synthetic_type_name,
            kind="composite",
            members=_parse_composite_members(
                member,
                owner_type_name=synthetic_type_name,
                types_by_name=types_by_name,
                context=context,
                path=member_path,
            ),
            since_version=_int_attrib(member, "sinceVersion", 0, context, member_path),
            description=member.attrib.get("description", ""),
            semantic_type=member.attrib.get("semanticType"),
            offset=member_offset,
            deprecated=_int_attrib(member, "deprecated", 0, context, member_path),
        )
        members.append(
            TypeRef(
                name=member_name,
                type_name=synthetic_type_name,
                length=member_length,
                offset=member_offset,
                since_version=_int_attrib(
                    member, "sinceVersion", 0, context, member_path
                ),
                deprecated=_int_attrib(
                    member, "deprecated", 0, context, member_path
                ),
                description=member.attrib.get("description", ""),
                semantic_type=member.attrib.get("semanticType"),
            )
        )
    return tuple(members)


def _parse_enum_values(
    node: ET.Element,
    context: ValidationContext,
    path: str,
    *,
    primitive_type: str,
) -> tuple[EnumValueDef, ...]:
    values: list[EnumValueDef] = []
    names_seen: set[str] = set()
    numbers_seen: set[int] = set()
    for child in node:
        if _tag_name(child.tag) != "validValue":
            continue
        name = _required_attrib(child, "name", context, path)
        if name in names_seen:
            context.error(f"{path} contains duplicate enum validValue name {name!r}")
        names_seen.add(name)
        text = child.attrib.get("value", (child.text or "").strip())
        if text == "":
            context.error(f"{path}.validValue[{name}] must contain an integer value")
        if primitive_type == "char" and len(text.encode("utf-8")) == 1:
            value = ord(text)
        else:
            try:
                value = int(text, 0)
            except ValueError as exc:
                context.error(f"{path}.validValue[{name}] must be integer, got {text!r}")
                raise RuntimeError("unreachable") from exc
        if value in numbers_seen:
            context.warning(f"{path} contains duplicate enum numeric value {value}")
        numbers_seen.add(value)
        values.append(
            EnumValueDef(
                name=name,
                value=value,
                description=child.attrib.get("description", ""),
                since_version=_int_attrib(child, "sinceVersion", 0, context, path),
                deprecated=_int_attrib(child, "deprecated", 0, context, path),
            )
        )
    return tuple(values)


def _resolve_encoding_primitive(
    encoding_type: str,
    types_by_name: dict[str, TypeDef],
    context: ValidationContext,
    path: str,
) -> tuple[str, TypeDef | None]:
    if encoding_type in PRIMITIVE_TYPE_NAMES:
        return encoding_type, None
    encoded_type = types_by_name.get(encoding_type)
    if (
        encoded_type is None
        or encoded_type.kind not in {"primitive", "type"}
        or encoded_type.primitive_type not in PRIMITIVE_TYPE_NAMES
    ):
        context.error(f"{path} uses unknown encodingType {encoding_type!r}")
    assert encoded_type is not None
    if encoded_type.length != 1:
        context.error(f"{path} encodingType {encoding_type!r} must have length 1")
    assert encoded_type.primitive_type is not None
    return encoded_type.primitive_type, encoded_type


def _parse_set_choices(
    node: ET.Element, context: ValidationContext, path: str
) -> tuple[SetChoiceDef, ...]:
    choices: list[SetChoiceDef] = []
    names_seen: set[str] = set()
    bits_seen: set[int] = set()
    for child in node:
        if _tag_name(child.tag) != "choice":
            continue
        name = _required_attrib(child, "name", context, path)
        if name in names_seen:
            context.error(f"{path} contains duplicate set choice name {name!r}")
        names_seen.add(name)
        text = (child.text or "").strip()
        if text == "":
            context.error(f"{path}.choice[{name}] must contain an integer bit position")
        try:
            bit = int(text, 0)
        except ValueError as exc:
            context.error(f"{path}.choice[{name}] must be integer, got {text!r}")
            raise RuntimeError("unreachable") from exc
        if bit in bits_seen:
            context.warning(f"{path} contains duplicate set bit position {bit}")
        bits_seen.add(bit)
        choices.append(
            SetChoiceDef(
                name=name,
                bit=bit,
                description=child.attrib.get("description", ""),
                since_version=_int_attrib(child, "sinceVersion", 0, context, path),
                deprecated=_int_attrib(child, "deprecated", 0, context, path),
            )
        )
    return tuple(choices)


def _parse_type_node(
    type_node: ET.Element,
    *,
    type_name: str,
    types_by_name: dict[str, TypeDef],
    context: ValidationContext,
    path: str,
) -> TypeDef:
    type_tag = _tag_name(type_node.tag)

    if type_tag == "type":
        primitive_type = _required_attrib(type_node, "primitiveType", context, path)
        length = _int_attrib(type_node, "length", 1, context, path)
        since_version = _int_attrib(type_node, "sinceVersion", 0, context, path)
        presence = type_node.attrib.get("presence", "required")
        if presence not in {"required", "optional", "constant"}:
            context.error(f"{path}.presence must be required/optional/constant")
        if primitive_type not in PRIMITIVE_TYPE_NAMES:
            context.error(f"{path} uses unknown primitiveType {primitive_type!r}")
        if length < 0:
            context.error(f"{path}.length must be >= 0")
        return TypeDef(
            name=type_name,
            kind=type_tag,
            primitive_type=primitive_type,
            length=length,
            since_version=since_version,
            presence=presence,
            null_value=type_node.attrib.get("nullValue"),
            min_value=type_node.attrib.get("minValue"),
            max_value=type_node.attrib.get("maxValue"),
            const_value=type_node.attrib.get("value")
            or ((type_node.text or "").strip() or None),
            description=type_node.attrib.get("description", ""),
            semantic_type=type_node.attrib.get("semanticType"),
            character_encoding=type_node.attrib.get("characterEncoding"),
            offset=_int_attrib(type_node, "offset", -1, context, path),
            deprecated=_int_attrib(type_node, "deprecated", 0, context, path),
            value_ref=type_node.attrib.get("valueRef"),
        )

    if type_tag == "composite":
        members = _parse_composite_members(
            type_node,
            owner_type_name=type_name,
            types_by_name=types_by_name,
            context=context,
            path=path,
        )
        return TypeDef(
            name=type_name,
            kind=type_tag,
            members=members,
            since_version=_int_attrib(type_node, "sinceVersion", 0, context, path),
            description=type_node.attrib.get("description", ""),
            semantic_type=type_node.attrib.get("semanticType"),
            offset=_int_attrib(type_node, "offset", -1, context, path),
            deprecated=_int_attrib(type_node, "deprecated", 0, context, path),
        )

    if type_tag == "enum":
        encoding_type = _required_attrib(type_node, "encodingType", context, path)
        primitive_type, encoded_type = _resolve_encoding_primitive(
            encoding_type, types_by_name, context, path
        )
        values = _parse_enum_values(
            type_node, context, path, primitive_type=primitive_type
        )
        return TypeDef(
            name=type_name,
            kind=type_tag,
            primitive_type=primitive_type,
            enum_values=values,
            since_version=_int_attrib(type_node, "sinceVersion", 0, context, path),
            presence=type_node.attrib.get("presence", "required"),
            null_value=type_node.attrib.get(
                "nullValue", encoded_type.null_value if encoded_type is not None else None
            ),
            min_value=type_node.attrib.get(
                "minValue", encoded_type.min_value if encoded_type is not None else None
            ),
            max_value=type_node.attrib.get(
                "maxValue", encoded_type.max_value if encoded_type is not None else None
            ),
            description=type_node.attrib.get("description", ""),
            semantic_type=type_node.attrib.get("semanticType"),
            offset=_int_attrib(type_node, "offset", -1, context, path),
            deprecated=_int_attrib(type_node, "deprecated", 0, context, path),
        )

    if type_tag == "set":
        encoding_type = _required_attrib(type_node, "encodingType", context, path)
        primitive_type, encoded_type = _resolve_encoding_primitive(
            encoding_type, types_by_name, context, path
        )
        choices = _parse_set_choices(type_node, context, path)
        return TypeDef(
            name=type_name,
            kind=type_tag,
            primitive_type=primitive_type,
            set_choices=choices,
            since_version=_int_attrib(type_node, "sinceVersion", 0, context, path),
            presence=type_node.attrib.get("presence", "required"),
            description=type_node.attrib.get("description", ""),
            semantic_type=type_node.attrib.get("semanticType"),
            offset=_int_attrib(type_node, "offset", -1, context, path),
            deprecated=_int_attrib(type_node, "deprecated", 0, context, path),
        )

    raise ValueError(f"unsupported type tag: {type_tag!r}")


def _parse_types(root: ET.Element, context: ValidationContext) -> dict[str, TypeDef]:
    types_by_name: dict[str, TypeDef] = {
        primitive: TypeDef(name=primitive, kind="primitive", primitive_type=primitive, length=1)
        for primitive in sorted(PRIMITIVE_TYPE_NAMES)
    }
    for types_node in root:
        if _tag_name(types_node.tag) != "types":
            continue
        package_name = types_node.attrib.get("package")
        for type_node in types_node:
            type_tag = _tag_name(type_node.tag)
            if type_tag not in {"type", "enum", "set", "composite"}:
                continue

            type_name = _required_attrib(type_node, "name", context, "types")
            context.validate_symbolic_name(type_name, "type")
            context.validate_identifier(type_name, "type")
            if type_name in types_by_name:
                context.error(f"types contains duplicate type name {type_name!r}")
            existing_names = set(types_by_name)
            type_def = _parse_type_node(
                type_node,
                type_name=type_name,
                types_by_name=types_by_name,
                context=context,
                path=f"types.{type_name}",
            )
            for new_name in set(types_by_name) - existing_names:
                types_by_name[new_name] = replace(
                    types_by_name[new_name], package_name=package_name
                )
            types_by_name[type_name] = replace(
                type_def, package_name=package_name
            )
    _validate_composite_offsets(types_by_name, context)
    return types_by_name


def _type_encoded_length(
    type_name: str,
    types_by_name: dict[str, TypeDef],
    *,
    active: set[str] | None = None,
) -> int:
    type_def = types_by_name.get(type_name)
    if type_def is None:
        return 0
    if type_def.presence == "constant":
        return 0
    if type_def.kind in {"primitive", "type"}:
        primitive_size = {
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
        }.get(type_def.primitive_type or "", 0)
        return primitive_size * type_def.length
    if type_def.kind in {"enum", "set"}:
        return _type_encoded_length(type_def.primitive_type or "", types_by_name)
    if type_def.kind != "composite":
        return 0
    active = set() if active is None else active
    if type_name in active:
        return 0
    active.add(type_name)
    offset = 0
    for member in type_def.members:
        if member.offset >= 0:
            offset = member.offset
        offset += _type_encoded_length(
            member.type_name, types_by_name, active=active
        ) * member.length
    active.remove(type_name)
    return offset


def _validate_composite_offsets(
    types_by_name: dict[str, TypeDef], context: ValidationContext
) -> None:
    for type_def in types_by_name.values():
        if type_def.kind != "composite":
            continue
        offset = 0
        for member in type_def.members:
            if member.type_name not in types_by_name:
                context.error(
                    f"types.{type_def.name}.{member.name} references unknown type "
                    f"{member.type_name!r}"
                )
            if member.offset >= 0:
                if member.offset < offset:
                    context.error(
                        f"types.{type_def.name}.{member.name} offset {member.offset} "
                        f"overlaps previous member ending at {offset}"
                    )
                offset = member.offset
            offset += (
                _type_encoded_length(member.type_name, types_by_name) * member.length
            )


def _phase_for_field_kind(kind: str) -> int:
    if kind == "field":
        return 0
    if kind == "group":
        return 1
    if kind == "data":
        return 2
    raise ValueError(f"unsupported field kind: {kind}")


def _parse_fields(
    nodes: list[ET.Element],
    *,
    types_by_name: dict[str, TypeDef],
    context: ValidationContext,
    path: str,
) -> tuple[FieldDef, ...]:
    fields: list[FieldDef] = []
    names_seen: set[str] = set()
    ids_seen: set[int] = set()
    current_phase = 0

    for node in nodes:
        kind = _tag_name(node.tag)
        if kind not in {"field", "group", "data"}:
            continue
        phase = _phase_for_field_kind(kind)
        if phase < current_phase:
            context.error(f"{path} violates field/group/data ordering at {kind!r}")
        current_phase = phase

        name = _required_attrib(node, "name", context, path)
        context.validate_symbolic_name(name, "field")
        context.validate_identifier(name, "field")
        field_path = f"{path}.{name}"

        field_id = _int_attrib(node, "id", -1, context, field_path)
        if field_id < 0:
            context.error(f"{field_path} requires non-negative id")

        if name in names_seen:
            context.error(f"{path} contains duplicate field name {name!r}")
        names_seen.add(name)
        if field_id in ids_seen:
            context.error(f"{path} contains duplicate field id {field_id}")
        ids_seen.add(field_id)

        if kind == "group":
            dimension_type = node.attrib.get("dimensionType", "groupSizeEncoding")
            dimension_def = types_by_name.get(dimension_type)
            if dimension_def is None:
                context.error(
                    f"{field_path} dimensionType {dimension_type!r} does not exist in types"
                )
            elif dimension_def.kind != "composite":
                context.error(
                    f"{field_path} dimensionType {dimension_type!r} must reference a composite"
                )
            children = _parse_fields(
                list(node),
                types_by_name=types_by_name,
                context=context,
                path=field_path,
            )
            fields.append(
                FieldDef(
                    name=name,
                    id=field_id,
                    kind=kind,
                    type_name=dimension_type,
                    since_version=_int_attrib(node, "sinceVersion", 0, context, field_path),
                    offset=_int_attrib(node, "offset", -1, context, field_path),
                    block_length=_int_attrib(node, "blockLength", 0, context, field_path),
                    description=node.attrib.get("description", ""),
                    semantic_type=node.attrib.get("semanticType"),
                    deprecated=_int_attrib(node, "deprecated", 0, context, field_path),
                    children=children,
                )
            )
            continue

        type_name = _required_attrib(node, "type", context, field_path)
        type_def = types_by_name.get(type_name)
        if type_def is None:
            context.error(f"{field_path} references unknown type {type_name!r}")
        if kind == "data" and type_def is not None and type_def.kind != "composite":
            context.error(f"{field_path} data field type must reference a composite")

        fields.append(
            FieldDef(
                name=name,
                id=field_id,
                kind=kind,
                type_name=type_name,
                since_version=_int_attrib(node, "sinceVersion", 0, context, field_path),
                presence=node.attrib.get("presence"),
                null_value=node.attrib.get("nullValue"),
                min_value=node.attrib.get("minValue"),
                max_value=node.attrib.get("maxValue"),
                const_value=node.attrib.get("value"),
                value_ref=node.attrib.get("valueRef"),
                offset=_int_attrib(node, "offset", -1, context, field_path),
                description=node.attrib.get("description", ""),
                semantic_type=node.attrib.get("semanticType"),
                epoch=node.attrib.get("epoch"),
                time_unit=node.attrib.get("timeUnit"),
                deprecated=_int_attrib(node, "deprecated", 0, context, field_path),
            )
        )

    return tuple(fields)


def _parse_messages(
    root: ET.Element,
    *,
    types_by_name: dict[str, TypeDef],
    context: ValidationContext,
) -> tuple[MessageDef, ...]:
    messages: list[MessageDef] = []
    ids_seen: set[int] = set()
    names_seen: set[str] = set()
    for node in root:
        if _tag_name(node.tag) != "message":
            continue
        name = _required_attrib(node, "name", context, "message")
        context.validate_symbolic_name(name, "message")
        context.validate_identifier(name, "message")
        message_path = f"message.{name}"
        message_id = _int_attrib(node, "id", -1, context, message_path)
        if message_id < 0:
            context.error(f"{message_path} requires non-negative id")
        if name in names_seen:
            context.error(f"schema contains duplicate message name {name!r}")
        names_seen.add(name)
        if message_id in ids_seen:
            context.error(f"schema contains duplicate message id {message_id}")
        ids_seen.add(message_id)

        block_length = _int_attrib(node, "blockLength", 0, context, message_path)
        if block_length < 0:
            context.error(f"{message_path}.blockLength must be >= 0")

        fields = _parse_fields(
            list(node),
            types_by_name=types_by_name,
            context=context,
            path=message_path,
        )
        fields, computed_block_length = _compute_field_offsets(
            fields, types_by_name, block_length=block_length, context=context
        )
        if block_length and computed_block_length > block_length:
            context.error(
                f"{message_path}.blockLength={block_length} is smaller than "
                f"computed length {computed_block_length}"
            )
        messages.append(
            MessageDef(
                name=name,
                id=message_id,
                block_length=block_length,
                fields=fields,
                computed_block_length=computed_block_length,
                description=node.attrib.get("description", ""),
                since_version=_int_attrib(node, "sinceVersion", 0, context, message_path),
                semantic_type=node.attrib.get("semanticType"),
                deprecated=_int_attrib(node, "deprecated", 0, context, message_path),
            )
        )

    if not messages:
        context.warning("schema contains no messages")
    return tuple(messages)


def _compute_field_offsets(
    fields: tuple[FieldDef, ...],
    types_by_name: dict[str, TypeDef],
    *,
    block_length: int,
    context: ValidationContext,
) -> tuple[tuple[FieldDef, ...], int]:
    output: list[FieldDef] = []
    offset = 0
    variable = False
    root_block_length = 0
    for field_def in fields:
        if field_def.offset >= 0 and field_def.offset < offset:
            context.error(
                f"field {field_def.name!r} offset {field_def.offset} overlaps "
                f"previous field ending at {offset}"
            )
        if not variable:
            if field_def.offset >= 0:
                offset = field_def.offset
            elif field_def.kind in {"group", "data"} and block_length:
                offset = block_length
        computed_offset = -1 if variable else offset
        computed_size = 0
        children = field_def.children
        if field_def.kind == "group":
            children, child_length = _compute_field_offsets(
                children,
                types_by_name,
                block_length=field_def.block_length,
                context=context,
            )
            computed_size = max(field_def.block_length, child_length)
            variable = True
        elif field_def.kind == "data":
            variable = True
        elif field_def.type_name is not None:
            type_def = types_by_name.get(field_def.type_name)
            presence = field_def.presence or (
                type_def.presence if type_def is not None else "required"
            )
            computed_size = (
                0
                if presence == "constant"
                else _type_encoded_length(field_def.type_name, types_by_name)
            )
            if not variable:
                offset += computed_size
                root_block_length = max(root_block_length, offset)
        output.append(
            replace(
                field_def,
                computed_offset=computed_offset,
                computed_block_length=computed_size,
                children=children,
            )
        )
    return tuple(output), root_block_length


def _validate_since_versions(
    schema_version: int,
    types_by_name: dict[str, TypeDef],
    messages: tuple[MessageDef, ...],
    context: ValidationContext,
) -> None:
    for type_def in types_by_name.values():
        if type_def.since_version > schema_version:
            context.error(
                f"types.{type_def.name}.sinceVersion={type_def.since_version} "
                f"> messageSchema.version={schema_version}"
            )

    def validate_fields(fields: tuple[FieldDef, ...], path: str) -> None:
        for field_def in fields:
            if field_def.since_version > schema_version:
                context.error(
                    f"{path}.{field_def.name}.sinceVersion={field_def.since_version} "
                    f"> messageSchema.version={schema_version}"
                )
            validate_fields(field_def.children, f"{path}.{field_def.name}")

    for message in messages:
        if message.since_version > schema_version:
            context.error(
                f"message.{message.name}.sinceVersion={message.since_version} "
                f"> messageSchema.version={schema_version}"
            )
        validate_fields(message.fields, f"message.{message.name}")


def _validate_enum_ranges(
    types_by_name: dict[str, TypeDef], context: ValidationContext
) -> None:
    for type_def in types_by_name.values():
        if type_def.kind != "enum":
            continue
        minimum = int(type_def.min_value, 0) if type_def.min_value is not None else None
        maximum = int(type_def.max_value, 0) if type_def.max_value is not None else None
        null_value = int(type_def.null_value, 0) if type_def.null_value is not None else None
        for valid_value in type_def.enum_values:
            if minimum is not None and valid_value.value < minimum:
                context.error(
                    f"enum value out of range: {type_def.name}.{valid_value.name}"
                )
            if maximum is not None and valid_value.value > maximum:
                context.error(
                    f"enum value out of range: {type_def.name}.{valid_value.name}"
                )
            if (
                type_def.presence == "optional"
                and null_value is not None
                and valid_value.value == null_value
            ):
                context.error(
                    f"enum null value collides with valid value: "
                    f"{type_def.name}.{valid_value.name}"
                )


def _validate_group_dimensions(
    fields: tuple[FieldDef, ...],
    types_by_name: dict[str, TypeDef],
    context: ValidationContext,
) -> None:
    for field_def in fields:
        if field_def.kind == "group" and field_def.type_name is not None:
            dimension = types_by_name.get(field_def.type_name)
            if dimension is not None and dimension.kind == "composite":
                num_member = next(
                    (member for member in dimension.members if member.name == "numInGroup"),
                    None,
                )
                if num_member is not None:
                    num_type = types_by_name.get(num_member.type_name)
                    if num_type is not None and num_type.primitive_type == "uint32":
                        if num_type.max_value is None:
                            context.error(
                                "maxValue must be set for uint32 numInGroup; "
                                "maximum allowed is 2147483647"
                            )
                        elif int(num_type.max_value, 0) > 2_147_483_647:
                            context.error(
                                "numInGroup maxValue exceeds 2147483647"
                            )
        _validate_group_dimensions(field_def.children, types_by_name, context)


def _validate_schema_semantics(
    schema_version: int,
    types_by_name: dict[str, TypeDef],
    messages: tuple[MessageDef, ...],
    context: ValidationContext,
) -> None:
    _validate_since_versions(schema_version, types_by_name, messages, context)
    _validate_enum_ranges(types_by_name, context)
    for message in messages:
        _validate_group_dimensions(message.fields, types_by_name, context)


def parse_schema(
    path: str | Path,
    *,
    xinclude: bool = False,
    validate: bool = True,
    warnings_fatal: bool = False,
    suppress_warnings: bool = False,
) -> SchemaDef:
    """Parse an XML schema file into an internal schema model."""

    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(f"Schema file not found: {source}")

    try:
        root = ET.parse(source).getroot()
        if xinclude:
            resolved_source = source.resolve()
            _expand_xincludes(
                root,
                base_dir=resolved_source.parent,
                include_stack={resolved_source},
            )
    except ET.ParseError as exc:
        raise ValueError(f"Invalid XML in schema {source}: {exc}") from exc

    if _tag_name(root.tag) != "messageSchema":
        raise ValueError(f"Expected messageSchema root element, got {root.tag!r}")

    context = ValidationContext(
        ValidationOptions(
            warnings_fatal=warnings_fatal,
            suppress_warnings=suppress_warnings,
            strict_names=False,
        )
    )

    package_name = root.attrib.get("package", "")
    schema_id = _int_attrib(root, "id", -1, context, "messageSchema")
    if schema_id < 0:
        context.error("messageSchema requires non-negative id")
    version = _int_attrib(root, "version", 0, context, "messageSchema")
    if version < 0:
        context.error("messageSchema.version must be >= 0")

    byte_order = root.attrib.get("byteOrder", "littleEndian")
    if validate and byte_order not in BYTE_ORDERS:
        context.error(f"messageSchema.byteOrder must be one of {sorted(BYTE_ORDERS)}")

    types_by_name = _parse_types(root, context)
    header_type = root.attrib.get("headerType", "messageHeader")
    header_def = types_by_name.get(header_type)
    if validate and header_def is None:
        context.error(f"messageSchema.headerType {header_type!r} is not defined in <types>")
    if validate and header_def is not None and header_def.kind != "composite":
        context.error("messageSchema.headerType must reference a composite type")

    messages = _parse_messages(root, types_by_name=types_by_name, context=context)
    if validate:
        _validate_schema_semantics(version, types_by_name, messages, context)

    return SchemaDef(
        package_name=package_name,
        id=schema_id,
        version=version,
        byte_order=byte_order,
        header_type=header_type,
        types_by_name=types_by_name,
        messages=messages,
        warnings=tuple(context.warnings),
        description=root.attrib.get("description", ""),
        semantic_version=root.attrib.get("semanticVersion", ""),
        namespace_name=root.attrib.get("namespace"),
    )
