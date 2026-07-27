"""Generate Python codec source from canonical SBE IR."""

from __future__ import annotations

from dataclasses import dataclass

from pysbe.codegen.naming import class_name, sanitize_identifier
from pysbe.codegen.view import FieldDef, MessageDef, SchemaView, TypeDef, schema_view_from_ir
from pysbe.ir import IrSchema

SchemaDef = SchemaView

PRIMITIVE_SIZE: dict[str, int] = {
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

PRIMITIVE_NULL_VALUE: dict[str, str] = {
    "char": "0",
    "int8": "-128",
    "uint8": "255",
    "int16": "-32768",
    "uint16": "65535",
    "int32": "-2147483648",
    "uint32": "4294967295",
    "float": "float('nan')",
    "int64": "-9223372036854775808",
    "uint64": "18446744073709551615",
    "double": "float('nan')",
}

NUMPY_DTYPE_LITERAL: dict[str, str] = {
    "char": "np.uint8",
    "int8": "np.int8",
    "uint8": "np.uint8",
    "int16": "np.int16",
    "uint16": "np.uint16",
    "int32": "np.int32",
    "uint32": "np.uint32",
    "float": "np.float32",
    "int64": "np.int64",
    "uint64": "np.uint64",
    "double": "np.float64",
}

STRUCT_CODE: dict[str, str] = {
    "char": "B",
    "int8": "b",
    "uint8": "B",
    "int16": "h",
    "uint16": "H",
    "int32": "i",
    "uint32": "I",
    "float": "f",
    "int64": "q",
    "uint64": "Q",
    "double": "d",
}


@dataclass(frozen=True)
class ResolvedType:
    """Resolved type metadata for code generation."""

    kind: str
    name: str
    primitive_type: str | None
    length: int
    encoded_length: int


@dataclass(frozen=True)
class FieldMeta:
    """Merged metadata from field + referenced type."""

    since_version: int
    presence: str
    const_value: str | None
    null_value: str | None
    min_value: str | None
    max_value: str | None


@dataclass(frozen=True)
class ContainerLayout:
    """Fixed field layout information for a message/group."""

    fixed_fields: list[tuple[FieldDef, int]]
    block_length: int


@dataclass(frozen=True)
class PropertySpec:
    """Property facade metadata for generated codec classes."""

    name: str
    writable: bool


def _append_docstring(lines: list[str], text: str, *, indent: int = 8) -> None:
    """Append a safely quoted generated docstring."""

    lines.append(f"{' ' * indent}{text!r}")


def _description_or_default(description: str, default: str) -> str:
    normalized = " ".join(description.split())
    return normalized if normalized else default


def _field_context(field: FieldDef, type_name: str, meta: FieldMeta) -> str:
    description = _description_or_default(
        field.description,
        f"Access the SBE {field.kind} `{field.name}`.",
    )
    identifier = f", id {field.id}" if field.id >= 0 else ""
    details = (
        f"SBE name `{field.name}`{identifier}; type `{type_name}`; "
        f"presence `{meta.presence}`; sinceVersion {meta.since_version}"
    )
    if field.deprecated > 0:
        details += f"; deprecated since version {field.deprecated}"
    return f"{description}\n\n{details}."


def _method_name(name: str) -> str:
    return sanitize_identifier(name)


def _struct_symbol(primitive_type: str) -> str:
    return f"_STRUCT_{primitive_type.upper()}"


def _cache_attr(method: str) -> str:
    return f"_cache_{method}"


def _default_null_literal(primitive_type: str) -> str:
    return PRIMITIVE_NULL_VALUE[primitive_type]


def _not_present_literal(meta: FieldMeta, primitive_type: str) -> str:
    explicit_null = _python_value_literal(meta.null_value, primitive_type)
    if explicit_null is not None:
        return explicit_null
    return _default_null_literal(primitive_type)


def _field_accessor_method_names(schema: SchemaDef, field: FieldDef, *, encoder: bool) -> list[str]:
    method = _method_name(field.name)
    if field.kind == "group":
        return [f"{method}_begin" if encoder else method]
    if field.kind == "data":
        if encoder:
            return [f"{method}_set"]
        return [method, f"{method}_as_str"]

    if field.type_name is None:
        raise ValueError(f"field {field.name!r} missing type")
    resolved = _resolve_type(schema, field.type_name)
    if resolved.kind in {"primitive", "enum", "set"} and resolved.length == 1:
        names = [method]
        if resolved.kind in {"enum", "set"}:
            names.append(f"{method}_raw")
        if encoder:
            names.append(f"{method}_set")
            if resolved.kind in {"enum", "set"}:
                names.append(f"{method}_set_raw")
        if resolved.kind == "set":
            names.append(f"{method}_has")
        if field.type_name in schema.types_by_name:
            type_def = schema.types_by_name[field.type_name]
            meta = _field_meta(schema, field, type_def)
            if resolved.primitive_type is not None and meta.presence == "optional":
                names.append(f"{method}_is_null")
                names.append(f"{method}_or_none")
        return names
    if resolved.kind == "primitive":
        names = [method]
        if encoder:
            names.append(f"{method}_set")
            if resolved.primitive_type == "char":
                names.append(f"{method}_set_str")
        if resolved.primitive_type == "char":
            names.append(f"{method}_as_str")
        return names
    if resolved.kind == "composite":
        return [method]
    raise ValueError(f"unsupported field type kind: {resolved.kind!r}")


def _assert_no_method_collisions(
    methods: list[str],
    *,
    class_label: str,
    reserved: set[str],
) -> None:
    seen: set[str] = set(reserved)
    for method in methods:
        if method in seen:
            raise ValueError(
                f"{class_label} contains duplicate generated method name {method!r}. "
                "Rename schema fields to avoid sanitized-name collisions."
            )
        seen.add(method)


def _resolve_type(schema: SchemaDef, type_name: str) -> ResolvedType:
    type_def = schema.types_by_name.get(type_name)
    if type_def is None:
        raise ValueError(f"unknown type {type_name!r}")
    if type_def.kind in {"primitive", "type"}:
        if type_def.primitive_type is None:
            raise ValueError(f"type {type_name!r} missing primitive type")
        size = PRIMITIVE_SIZE[type_def.primitive_type] * type_def.length
        return ResolvedType(
            kind="primitive",
            name=type_name,
            primitive_type=type_def.primitive_type,
            length=type_def.length,
            encoded_length=size,
        )
    if type_def.kind in {"enum", "set"}:
        if type_def.primitive_type is None:
            raise ValueError(f"type {type_name!r} missing primitive type")
        return ResolvedType(
            kind=type_def.kind,
            name=type_name,
            primitive_type=type_def.primitive_type,
            length=1,
            encoded_length=PRIMITIVE_SIZE[type_def.primitive_type],
        )
    if type_def.kind != "composite":
        raise ValueError(f"unsupported type kind {type_def.kind!r}")
    size = 0
    for member in type_def.members:
        member_type = _resolve_type(schema, member.type_name)
        member_offset = member.offset if member.offset >= 0 else size
        size = max(
            size,
            member_offset + member_type.encoded_length * member.length,
        )
    return ResolvedType(
        kind="composite",
        name=type_name,
        primitive_type=None,
        length=1,
        encoded_length=size,
    )


def _field_meta(schema: SchemaDef, field: FieldDef, type_def: TypeDef) -> FieldMeta:
    return FieldMeta(
        since_version=max(field.since_version, type_def.since_version),
        presence=field.presence or type_def.presence,
        const_value=field.const_value or type_def.const_value,
        null_value=field.null_value or type_def.null_value,
        min_value=field.min_value or type_def.min_value,
        max_value=field.max_value or type_def.max_value,
    )


def _property_spec_for_field(
    schema: SchemaDef,
    field: FieldDef,
    *,
    encoder: bool,
) -> PropertySpec | None:
    if field.kind != "field" or field.type_name is None:
        return None
    resolved = _resolve_type(schema, field.type_name)
    if resolved.kind not in {"primitive", "enum", "set"} or resolved.length != 1:
        return None
    type_def = schema.types_by_name[field.type_name]
    meta = _field_meta(schema, field, type_def)
    return PropertySpec(
        name=_method_name(field.name),
        writable=encoder and meta.presence != "constant",
    )


def _emit_fields_facade(lines: list[str], specs: list[PropertySpec]) -> None:
    if not specs:
        return
    names = [spec.name for spec in specs]
    _assert_no_method_collisions(
        names,
        class_label="Fields facade",
        reserved={"__init__", "_owner"},
    )

    lines.extend(
        [
            "    class _Fields:",
            "        \"\"\"Property-style facade for scalar fixed fields.\"\"\"",
            "        def __init__(self, owner):",
            "            \"\"\"Bind the facade to its owning codec flyweight.\"\"\"",
            "            self._owner = owner",
            "",
        ]
    )
    for spec in specs:
        lines.append("        @property")
        lines.append(f"        def {spec.name}(self):")
        _append_docstring(
            lines,
            f"Return `{spec.name}` through the canonical accessor.",
            indent=12,
        )
        lines.append(f"            return self._owner.{spec.name}()")
        lines.append("")
        if spec.writable:
            lines.append(f"        @{spec.name}.setter")
            lines.append(f"        def {spec.name}(self, value):")
            lines.append(f"            self._owner.{spec.name}_set(value)")
            lines.append("")

    lines.extend(
        [
            "    @property",
            "    def fields(self):",
            "        \"\"\"Return the cached scalar-field property facade.\"\"\"",
            "        if self._fields is None:",
            "            self._fields = self._Fields(self)",
            "        return self._fields",
            "",
        ]
    )


def _python_value_literal(value: str | None, primitive_type: str | None) -> str | None:
    if value is None:
        return None
    if primitive_type in {"float", "double"}:
        return repr(float(value))
    if primitive_type == "char":
        if value.startswith("0x") or value.lstrip("-").isdigit():
            return str(int(value, 0))
        if len(value) == 1:
            return str(ord(value))
        return str(ord(value[0]))
    if primitive_type is None:
        return repr(value)
    return str(int(value, 0))


def _container_layout(schema: SchemaDef, fields: tuple[FieldDef, ...]) -> ContainerLayout:
    fixed_fields: list[tuple[FieldDef, int]] = []
    offset = 0
    for field in fields:
        if field.kind != "field":
            break
        if field.type_name is None:
            raise ValueError(f"field {field.name!r} missing type")
        field_offset = field.computed_offset if field.computed_offset >= 0 else offset
        fixed_fields.append((field, field_offset))
        offset = max(
            offset,
            field_offset + _resolve_type(schema, field.type_name).encoded_length,
        )
    return ContainerLayout(fixed_fields=fixed_fields, block_length=offset)


def _composite_member_layout(
    schema: SchemaDef,
    type_def: TypeDef,
) -> list[tuple[str, str, int, int]]:
    layout: list[tuple[str, str, int, int]] = []
    offset = 0
    for member in type_def.members:
        resolved = _resolve_type(schema, member.type_name)
        size = resolved.encoded_length * member.length
        member_offset = member.offset if member.offset >= 0 else offset
        layout.append((member.name, member.type_name, member.length, member_offset))
        offset = max(offset, member_offset + size)
    return layout


def _dimension_spec(schema: SchemaDef, type_name: str) -> tuple[str, str, int, int]:
    type_def = schema.types_by_name[type_name]
    if type_def.kind != "composite" or len(type_def.members) < 2:
        raise ValueError(f"dimension type {type_name!r} must be composite with 2 members")
    first = _resolve_type(schema, type_def.members[0].type_name)
    second = _resolve_type(schema, type_def.members[1].type_name)
    if first.primitive_type is None or second.primitive_type is None:
        raise ValueError("dimension members must resolve to primitive types")
    first_size = first.encoded_length * type_def.members[0].length
    second_size = second.encoded_length * type_def.members[1].length
    return first.primitive_type, second.primitive_type, first_size, first_size + second_size


def _var_data_length_type(schema: SchemaDef, type_name: str) -> str:
    type_def = schema.types_by_name[type_name]
    if type_def.kind != "composite" or len(type_def.members) < 2:
        raise ValueError(f"var-data type {type_name!r} must be a composite")
    length_member = _resolve_type(schema, type_def.members[0].type_name)
    if length_member.primitive_type is None:
        raise ValueError(f"var-data type {type_name!r} length member must be primitive")
    return length_member.primitive_type


def _var_data_character_encoding(schema: SchemaDef, type_name: str) -> str:
    type_def = schema.types_by_name[type_name]
    if type_def.kind != "composite" or len(type_def.members) < 2:
        raise ValueError(f"var-data type {type_name!r} must be a composite")
    data_type = schema.types_by_name[type_def.members[1].type_name]
    return data_type.character_encoding or "UTF-8"


def _emit_enum_and_set_types(schema: SchemaDef) -> str:
    lines: list[str] = []
    for type_def in sorted(schema.types_by_name.values(), key=lambda item: item.name):
        type_class = class_name(type_def.name)
        if type_def.kind == "enum":
            lines.append(f"class {type_class}(IntEnum):")
            description = _description_or_default(
                type_def.description,
                f"Values for the SBE enum `{type_def.name}`.",
            )
            _append_docstring(
                lines,
                f"{description}\n\nEncoded as `{type_def.primitive_type}`.",
                indent=4,
            )
            if not type_def.enum_values:
                lines.append("    pass")
            for value in type_def.enum_values:
                lines.append(f"    {sanitize_identifier(value.name).upper()} = {value.value}")
            lines.append("")
        elif type_def.kind == "set":
            lines.append(f"class {type_class}(IntFlag):")
            description = _description_or_default(
                type_def.description,
                f"Flags for the SBE bit set `{type_def.name}`.",
            )
            _append_docstring(
                lines,
                f"{description}\n\nEncoded as `{type_def.primitive_type}`.",
                indent=4,
            )
            if not type_def.set_choices:
                lines.append("    pass")
            for choice in type_def.set_choices:
                lines.append(f"    {sanitize_identifier(choice.name).upper()} = 1 << {choice.bit}")
            lines.append("")
    return "\n".join(lines)


def _emit_scalar_accessor(
    lines: list[str],
    *,
    field: FieldDef,
    type_name: str,
    method: str,
    offset_expr: str,
    primitive_type: str,
    meta: FieldMeta,
    encoder: bool,
    value_class: str | None = None,
    value_kind: str | None = None,
) -> None:
    const_literal = _python_value_literal(meta.const_value, primitive_type)
    min_literal = _python_value_literal(meta.min_value, primitive_type)
    max_literal = _python_value_literal(meta.max_value, primitive_type)
    null_literal = _not_present_literal(meta, primitive_type)
    struct_symbol = _struct_symbol(primitive_type)
    size = PRIMITIVE_SIZE[primitive_type]
    context = _field_context(field, type_name, meta)

    raw_method = f"{method}_raw" if value_class is not None else method
    lines.append(f"    def {raw_method}(self) -> int | float:")
    raw_description = (
        f"Return the raw integer encoding for `{field.name}`."
        if value_class is not None
        else f"Return the value of `{field.name}`."
    )
    _append_docstring(lines, f"{raw_description}\n\n{context}")
    if meta.since_version > 0:
        lines.append(f"        if self.acting_version < {meta.since_version}:")
        lines.append(f"            return {null_literal}")
    if meta.presence == "constant" and const_literal is not None:
        lines.append(f"        return {const_literal}")
    else:
        lines.append("        if BOUNDS_CHECKS_ENABLED:")
        lines.append(f"            ensure_capacity(self.buffer, {offset_expr}, {size})")
        lines.append(f"        return {struct_symbol}.unpack_from(self.buffer, {offset_expr})[0]")
    lines.append("")
    if value_class is not None:
        return_type = (
            f"{value_class} | int" if value_kind == "enum" else value_class
        )
        lines.append(f"    def {method}(self) -> {return_type}:")
        typed_description = (
            f"Return `{field.name}` as `{value_class}` when known, otherwise `int`."
            if value_kind == "enum"
            else f"Return `{field.name}` as `{value_class}`."
        )
        _append_docstring(lines, f"{typed_description}\n\n{context}")
        lines.append(f"        value = self.{raw_method}()")
        if value_kind == "enum":
            lines.append("        try:")
            lines.append(f"            return {value_class}(value)")
            lines.append("        except ValueError:")
            lines.append("            return value")
        else:
            lines.append(f"        return {value_class}(value)")
        lines.append("")

    if meta.presence == "optional":
        lines.append(f"    def {method}_is_null(self):")
        _append_docstring(lines, f"Return whether `{field.name}` contains its null value.")
        lines.append(f"        value = self.{raw_method}()")
        if primitive_type in {"float", "double"}:
            lines.append("        return np.isnan(value)")
        else:
            lines.append(f"        return value == {null_literal}")
        lines.append("")
        lines.append(f"    def {method}_or_none(self):")
        _append_docstring(lines, f"Return `{field.name}` or `None` when it is null.")
        lines.append(f"        value = self.{method}()")
        lines.append(f"        return None if self.{method}_is_null() else value")
        lines.append("")

    if not encoder:
        return

    lines.append(f"    def {method}_set(self, value) -> Self:")
    _append_docstring(
        lines,
        f"Set `{field.name}` and return this encoder for fluent chaining.\n\n{context}",
    )
    if meta.since_version > 0:
        lines.append(f"        if self.acting_version < {meta.since_version}:")
        lines.append("            raise ValueError('field not present in acting version')")
    if meta.presence == "constant":
        lines.append("        raise ValueError('cannot set constant field')")
        lines.append("")
        return
    if meta.presence == "optional":
        lines.append("        if value is None:")
        lines.append(f"            value = {null_literal}")
    if value_class is not None:
        lines.append("        value = int(value)")
    if min_literal is not None:
        lines.append(f"        if value < {min_literal}:")
        lines.append("            raise ValueError('value below minValue')")
    if max_literal is not None:
        lines.append(f"        if value > {max_literal}:")
        lines.append("            raise ValueError('value above maxValue')")
    lines.append("        if BOUNDS_CHECKS_ENABLED:")
    lines.append(f"            ensure_capacity(self.buffer, {offset_expr}, {size})")
    lines.append(f"        {struct_symbol}.pack_into(self.buffer, {offset_expr}, value)")
    lines.append("        return self")
    lines.append("")
    if value_class is not None:
        lines.append(f"    def {method}_set_raw(self, value) -> Self:")
        _append_docstring(
            lines,
            f"Set the raw integer encoding for `{field.name}` and return this encoder.",
        )
        lines.append(f"        return self.{method}_set(value)")
        lines.append("")


def _emit_primitive_array_accessor(
    lines: list[str],
    *,
    field: FieldDef,
    type_name: str,
    method: str,
    offset_expr: str,
    primitive_type: str,
    length: int,
    meta: FieldMeta,
    encoder: bool,
    character_encoding: str | None = None,
) -> None:
    context = _field_context(field, type_name, meta)
    lines.append(f"    def {method}(self) -> np.ndarray:")
    mutability = "writable" if encoder else "read-only"
    _append_docstring(
        lines,
        f"Return `{field.name}` as a zero-copy {mutability} NumPy view "
        f"with {length} elements.\n\n{context}",
    )
    if meta.since_version > 0:
        lines.append(f"        if self.acting_version < {meta.since_version}:")
        lines.append(f"            return np.empty(0, dtype={NUMPY_DTYPE_LITERAL[primitive_type]})")
    lines.append(
        "        return view_primitive_array("
        f"self.buffer, {offset_expr}, {primitive_type!r}, {length}, "
        f"byte_order=BYTE_ORDER, writable={str(encoder)})"
    )
    lines.append("")
    if encoder:
        lines.append(f"    def {method}_set(self, values) -> Self:")
        _append_docstring(
            lines,
            f"Copy exactly {length} values into `{field.name}` and return this encoder."
            f"\n\n{context}",
        )
        if meta.since_version > 0:
            lines.append(f"        if self.acting_version < {meta.since_version}:")
            lines.append("            raise ValueError('field not present in acting version')")
        lines.append(f"        target = self.{method}()")
        lines.append("        source = np.asarray(values, dtype=target.dtype)")
        lines.append(f"        if source.ndim != 1 or source.size != {length}:")
        lines.append(
            f"            raise ValueError('array field requires exactly {length} values')"
        )
        lines.append("        np.copyto(target, source)")
        lines.append("        return self")
        lines.append("")
        if primitive_type == "char":
            encoding = character_encoding or "US-ASCII"
            lines.append(f"    def {method}_set_str(self, text: str) -> Self:")
            _append_docstring(
                lines,
                f"Encode `{field.name}` as strict {encoding} text, NUL-pad it to "
                f"{length} bytes, and return this encoder.",
            )
            lines.append(f"        encoded = text.encode({encoding!r}, errors='strict')")
            lines.append(f"        if len(encoded) > {length}:")
            lines.append(
                f"            raise ValueError('encoded text exceeds fixed length {length}')"
            )
            lines.append(f"        padded = encoded + b'\\x00' * ({length} - len(encoded))")
            lines.append(f"        self.{method}_set(np.frombuffer(padded, dtype=np.uint8))")
            lines.append("        return self")
            lines.append("")
    if primitive_type == "char":
        encoding = character_encoding or "US-ASCII"
        lines.append(f"    def {method}_as_str(self) -> str:")
        _append_docstring(
            lines,
            f"Decode `{field.name}` as strict {encoding} text and strip trailing NULs.",
        )
        lines.append(f"        value = self.{method}()")
        if meta.since_version > 0:
            lines.append(f"        if self.acting_version < {meta.since_version}:")
            lines.append("            return ''")
        lines.append(
            f"        return bytes(value).decode({encoding!r}, errors='strict').rstrip('\\x00')"
        )
        lines.append("")


def _emit_field_accessor(
    lines: list[str],
    *,
    schema: SchemaDef,
    field: FieldDef,
    offset_expr: str,
    base_expr: str,
    encoder: bool,
    owner_prefix: str,
) -> None:
    if field.type_name is None:
        raise ValueError(f"field {field.name!r} missing type")
    type_def = schema.types_by_name[field.type_name]
    resolved = _resolve_type(schema, field.type_name)
    meta = _field_meta(schema, field, type_def)
    method = _method_name(field.name)

    if resolved.kind in {"primitive", "enum", "set"} and resolved.length == 1:
        assert resolved.primitive_type is not None
        _emit_scalar_accessor(
            lines,
            field=field,
            type_name=field.type_name,
            method=method,
            offset_expr=offset_expr,
            primitive_type=resolved.primitive_type,
            meta=meta,
            encoder=encoder,
            value_class=(
                class_name(type_def.name)
                if resolved.kind in {"enum", "set"}
                else None
            ),
            value_kind=resolved.kind,
        )
        if resolved.kind == "set":
            lines.append(f"    def {method}_has(self, flag):")
            _append_docstring(
                lines,
                f"Return whether `{field.name}` contains the requested flag.",
            )
            lines.append(f"        value = self.{method}()")
            lines.append("        return bool(value & flag)")
            lines.append("")
        return

    if resolved.kind == "primitive":
        assert resolved.primitive_type is not None
        _emit_primitive_array_accessor(
            lines,
            field=field,
            type_name=field.type_name,
            method=method,
            offset_expr=offset_expr,
            primitive_type=resolved.primitive_type,
            length=resolved.length,
            meta=meta,
            encoder=encoder,
            character_encoding=type_def.character_encoding,
        )
        return

    if resolved.kind == "composite":
        suffix = "Encoder" if encoder else "Decoder"
        nested_class = f"{class_name(field.type_name)}{suffix}"
        cache_attr = _cache_attr(method)
        lines.append(f"    def {method}(self):")
        _append_docstring(
            lines,
            f"Return the reusable `{nested_class}` flyweight for `{field.name}`."
            f"\n\n{_field_context(field, field.type_name, meta)}",
        )
        if meta.since_version > 0:
            lines.append(f"        if self.acting_version < {meta.since_version}:")
            lines.append("            return None")
        lines.append(f"        cached = self.{cache_attr}")
        lines.append("        if cached is None:")
        lines.append(
            f"            cached = {nested_class}("
            f"self.buffer, {offset_expr}, self.acting_version)"
        )
        lines.append(f"            self.{cache_attr} = cached")
        lines.append("        else:")
        lines.append(f"            cached.reset(self.buffer, {offset_expr}, self.acting_version)")
        lines.append("        return cached")
        lines.append("")
        return

    raise ValueError(f"unsupported field type kind: {resolved.kind!r}")


def _emit_data_accessor(
    lines: list[str],
    *,
    schema: SchemaDef,
    field: FieldDef,
    encoder: bool,
) -> None:
    if field.type_name is None:
        raise ValueError(f"data field {field.name!r} missing type")
    type_def = schema.types_by_name[field.type_name]
    meta = _field_meta(schema, field, type_def)
    method = _method_name(field.name)
    length_type = _var_data_length_type(schema, field.type_name)
    character_encoding = _var_data_character_encoding(schema, field.type_name)
    context = _field_context(field, field.type_name, meta)

    if encoder:
        length_struct = _struct_symbol(length_type)
        length_size = PRIMITIVE_SIZE[length_type]
        lines.append(
            f"    def {method}_set("
            "self, data: str | bytes | bytearray | memoryview) -> Self:"
        )
        _append_docstring(
            lines,
            f"Write `{field.name}` as strict {character_encoding} text or raw bytes, "
            f"advance the shared cursor, and return this encoder.\n\n{context}",
        )
        if meta.since_version > 0:
            lines.append(f"        if self.acting_version < {meta.since_version}:")
            lines.append("            raise ValueError('field not present in acting version')")
        lines.append(
            f"        payload = data.encode({character_encoding!r}, errors='strict') "
            "if isinstance(data, str) else data"
        )
        lines.append(
            "        next_pos = write_vardata_fast("
            f"self.buffer, self.position_ptr.value, payload, length_struct={length_struct}, "
            f"length_size={length_size})"
        )
        lines.append("        self.position_ptr.value = next_pos")
        lines.append("        return self")
        lines.append("")
        return

    length_struct = _struct_symbol(length_type)
    length_size = PRIMITIVE_SIZE[length_type]
    lines.append(f"    def {method}(self) -> memoryview:")
    _append_docstring(
        lines,
        f"Return `{field.name}` as a zero-copy read-only view and advance the "
        f"shared cursor.\n\n{context}",
    )
    if meta.since_version > 0:
        lines.append(f"        if self.acting_version < {meta.since_version}:")
        lines.append("            return memoryview(b'')")
    lines.append(
        "        data, next_pos = read_vardata_fast("
        f"self.buffer, self.position_ptr.value, length_struct={length_struct}, "
        f"length_size={length_size})"
    )
    lines.append("        self.position_ptr.value = next_pos")
    lines.append("        return data")
    lines.append("")
    lines.append(f"    def {method}_as_str(self) -> str:")
    _append_docstring(
        lines,
        f"Decode `{field.name}` as strict {character_encoding} text and advance "
        "the shared cursor.",
    )
    if meta.since_version > 0:
        lines.append(f"        if self.acting_version < {meta.since_version}:")
        lines.append("            return ''")
    lines.append(
        f"        return bytes(self.{method}()).decode("
        f"{character_encoding!r}, errors='strict')"
    )
    lines.append("")


def _group_class_name(prefix: str, field_name: str, encoder: bool) -> str:
    suffix = "Encoder" if encoder else "Decoder"
    return f"{class_name(prefix)}{class_name(field_name)}{suffix}"


def _emit_group_codecs(
    schema: SchemaDef,
    *,
    prefix: str,
    group_field: FieldDef,
    nested_code: list[str],
    pythonic_properties: bool,
) -> tuple[str, str]:
    if group_field.type_name is None:
        raise ValueError(f"group {group_field.name!r} missing dimension type")
    enc_name = _group_class_name(prefix, group_field.name, encoder=True)
    dec_name = _group_class_name(prefix, group_field.name, encoder=False)
    dim_block_type, dim_count_type, _, dim_size = _dimension_spec(schema, group_field.type_name)
    layout = _container_layout(schema, group_field.children)
    group_meta = _field_meta(
        schema,
        group_field,
        schema.types_by_name[group_field.type_name],
    )
    group_context = _field_context(group_field, group_field.type_name, group_meta)
    group_description = _description_or_default(
        group_field.description,
        f"Generated flyweight for the `{group_field.name}` repeating group.",
    )
    iterator_note = (
        "Iteration advances the shared message cursor and reuses one mutable entry "
        "flyweight. Consume entry data before advancing and do not retain entries."
    )
    group_doc = f"{group_description}\n\n{iterator_note}\n\n{group_context}"

    enc_methods: list[str] = []
    dec_methods: list[str] = []
    enc_props: list[PropertySpec] = []
    dec_props: list[PropertySpec] = []
    cache_attrs: list[str] = []
    for field, _ in layout.fixed_fields:
        enc_methods.extend(_field_accessor_method_names(schema, field, encoder=True))
        dec_methods.extend(_field_accessor_method_names(schema, field, encoder=False))
        if field.type_name is not None:
            resolved = _resolve_type(schema, field.type_name)
            if resolved.kind == "composite":
                cache_attrs.append(_cache_attr(_method_name(field.name)))
        if pythonic_properties:
            enc_prop = _property_spec_for_field(schema, field, encoder=True)
            dec_prop = _property_spec_for_field(schema, field, encoder=False)
            if enc_prop is not None:
                enc_props.append(enc_prop)
            if dec_prop is not None:
                dec_props.append(dec_prop)
    for child in group_field.children:
        if child.kind in {"group", "data"}:
            enc_methods.extend(_field_accessor_method_names(schema, child, encoder=True))
            dec_methods.extend(_field_accessor_method_names(schema, child, encoder=False))
            if child.kind == "group":
                cache_attrs.append(_cache_attr(_method_name(child.name)))
    _assert_no_method_collisions(
        enc_methods,
        class_label=enc_name,
        reserved={"__init__", "reset", "next", "__next__", "__iter__", "fields", "_fields"},
    )
    _assert_no_method_collisions(
        dec_methods,
        class_label=dec_name,
        reserved={"__init__", "reset", "__next__", "__iter__", "fields", "_fields"},
    )

    # Nested group classes first.
    for child in group_field.children:
        if child.kind == "group":
            child_enc, child_dec = _emit_group_codecs(
                schema,
                prefix=f"{prefix}{class_name(group_field.name)}",
                group_field=child,
                nested_code=nested_code,
                pythonic_properties=pythonic_properties,
            )
            nested_code.extend([child_enc, "", child_dec, ""])

    enc_lines = [
        f"class {enc_name}:",
        f"    {group_doc!r}",
        f"    BLOCK_LENGTH = {layout.block_length}",
        "    def __init__(self, buffer, position_ptr, count, acting_version=SCHEMA_VERSION):",
        "        \"\"\"Bind this group encoder to a buffer and shared cursor.\"\"\"",
        "        self.buffer = to_memoryview(buffer, writable=True)",
        "        self.position_ptr = position_ptr",
        "        self.count = int(count)",
        "        self.index = 0",
        "        self.entry_offset = 0",
        "        self.acting_version = acting_version",
        "        self._fields = None",
        *[f"        self.{attr} = None" for attr in cache_attrs],
        "",
        "    def reset(self, buffer, position_ptr, count, acting_version=SCHEMA_VERSION):",
        "        \"\"\"Rebind and rewind this reusable group encoder.\"\"\"",
        "        self.buffer = to_memoryview(buffer, writable=True)",
        "        self.position_ptr = position_ptr",
        "        self.count = int(count)",
        "        self.index = 0",
        "        self.entry_offset = 0",
        "        self.acting_version = acting_version",
        "        return self",
        "",
        "    def next(self):",
        "        \"\"\"Advance to and return the next reusable group entry flyweight.\"\"\"",
        "        if self.index >= self.count:",
        "            raise StopIteration('group cursor exhausted')",
        "        self.entry_offset = self.position_ptr.value",
        "        self.position_ptr.value += self.BLOCK_LENGTH",
        "        self.index += 1",
        "        return self",
        "",
        "    __next__ = next",
        "    def __iter__(self):",
        "        return self",
        "",
    ]
    if pythonic_properties:
        _emit_fields_facade(enc_lines, enc_props)

    for field, offset in layout.fixed_fields:
        _emit_field_accessor(
            enc_lines,
            schema=schema,
            field=field,
            offset_expr=f"self.entry_offset + {offset}",
            base_expr="self.entry_offset",
            encoder=True,
            owner_prefix=f"{prefix}{class_name(group_field.name)}",
        )

    for child in group_field.children:
        if child.kind == "group":
            child_enc_name = _group_class_name(
                f"{prefix}{class_name(group_field.name)}", child.name, encoder=True
            )
            if child.type_name is None:
                raise ValueError("nested group missing dimension type")
            child_block_type, child_count_type, _, child_dim_size = _dimension_spec(
                schema, child.type_name
            )
            child_block_struct = _struct_symbol(child_block_type)
            child_count_struct = _struct_symbol(child_count_type)
            child_layout = _container_layout(schema, child.children)
            child_meta = _field_meta(schema, child, schema.types_by_name[child.type_name])
            method = _method_name(child.name)
            cache_attr = _cache_attr(method)
            enc_lines.append(f"    def {method}_begin(self, count):")
            _append_docstring(
                enc_lines,
                f"Begin `{child.name}` with `count` entries and return its reusable "
                f"encoder iterator.\n\n"
                f"{_field_context(child, child.type_name, child_meta)}\n\n{iterator_note}",
            )
            if child_meta.since_version > 0:
                enc_lines.append(f"        if self.acting_version < {child_meta.since_version}:")
                enc_lines.append(
                    "            raise ValueError('field not present in acting version')"
                )
            enc_lines.append("        position = self.position_ptr.value")
            enc_lines.append("        if BOUNDS_CHECKS_ENABLED:")
            enc_lines.append(
                f"            ensure_capacity(self.buffer, position, {child_dim_size})"
            )
            enc_lines.append(
                f"        encoded_block_length = {child_block_struct}.pack("
                f"{child_layout.block_length})"
            )
            enc_lines.append(
                f"        encoded_count = {child_count_struct}.pack(count)"
            )
            enc_lines.append(
                f"        self.buffer[position:position + "
                f"{PRIMITIVE_SIZE[child_block_type]}] = encoded_block_length"
            )
            enc_lines.append(
                f"        self.buffer[position + {PRIMITIVE_SIZE[child_block_type]}:"
                f"position + {child_dim_size}] = encoded_count"
            )
            enc_lines.append(f"        self.position_ptr.value = position + {child_dim_size}")
            enc_lines.append(f"        cached = self.{cache_attr}")
            enc_lines.append("        if cached is None:")
            enc_lines.append(
                f"            cached = {child_enc_name}("
                "self.buffer, self.position_ptr, count, self.acting_version)"
            )
            enc_lines.append(f"            self.{cache_attr} = cached")
            enc_lines.append("        else:")
            enc_lines.append(
                "            cached.reset("
                "self.buffer, self.position_ptr, count, self.acting_version)"
            )
            enc_lines.append("        return cached")
            enc_lines.append("")
        elif child.kind == "data":
            _emit_data_accessor(enc_lines, schema=schema, field=child, encoder=True)

    dec_lines = [
        f"class {dec_name}:",
        f"    {group_doc!r}",
        "    def __init__(",
        "        self, buffer, position_ptr, count, block_length,",
        "        acting_version=SCHEMA_VERSION",
        "    ):",
        "        \"\"\"Bind this group decoder to a buffer and shared cursor.\"\"\"",
        "        self.buffer = to_memoryview(buffer, writable=False)",
        "        self.position_ptr = position_ptr",
        "        self.count = int(count)",
        "        self.block_length = int(block_length)",
        "        self.index = 0",
        "        self.entry_offset = 0",
        "        self.acting_version = acting_version",
        "        self._fields = None",
        *[f"        self.{attr} = None" for attr in cache_attrs],
        "",
        "    def reset(",
        "        self, buffer, position_ptr, count, block_length,",
        "        acting_version=SCHEMA_VERSION",
        "    ):",
        "        \"\"\"Rebind and rewind this reusable group decoder.\"\"\"",
        "        self.buffer = to_memoryview(buffer, writable=False)",
        "        self.position_ptr = position_ptr",
        "        self.count = int(count)",
        "        self.block_length = int(block_length)",
        "        self.index = 0",
        "        self.entry_offset = 0",
        "        self.acting_version = acting_version",
        "        return self",
        "",
        "    def __next__(self):",
        "        \"\"\"Advance to and return the next reusable group entry flyweight.\"\"\"",
        "        if self.index >= self.count:",
        "            raise StopIteration",
        "        self.entry_offset = self.position_ptr.value",
        "        self.position_ptr.value += self.block_length",
        "        self.index += 1",
        "        return self",
        "",
        "    def __iter__(self):",
        "        return self",
        "",
    ]
    if pythonic_properties:
        _emit_fields_facade(dec_lines, dec_props)

    for field, offset in layout.fixed_fields:
        _emit_field_accessor(
            dec_lines,
            schema=schema,
            field=field,
            offset_expr=f"self.entry_offset + {offset}",
            base_expr="self.entry_offset",
            encoder=False,
            owner_prefix=f"{prefix}{class_name(group_field.name)}",
        )

    for child in group_field.children:
        if child.kind == "group":
            child_dec_name = _group_class_name(
                f"{prefix}{class_name(group_field.name)}", child.name, encoder=False
            )
            if child.type_name is None:
                raise ValueError("nested group missing dimension type")
            child_block_type, child_count_type, _, child_dim_size = _dimension_spec(
                schema, child.type_name
            )
            child_block_struct = _struct_symbol(child_block_type)
            child_count_struct = _struct_symbol(child_count_type)
            child_meta = _field_meta(schema, child, schema.types_by_name[child.type_name])
            child_layout = _container_layout(schema, child.children)
            method = _method_name(child.name)
            cache_attr = _cache_attr(method)
            dec_lines.append(f"    def {method}(self):")
            _append_docstring(
                dec_lines,
                f"Return the reusable decoder iterator for nested group `{child.name}` "
                f"and advance the shared cursor.\n\n"
                f"{_field_context(child, child.type_name, child_meta)}\n\n{iterator_note}",
            )
            if child_meta.since_version > 0:
                dec_lines.append(f"        if self.acting_version < {child_meta.since_version}:")
                dec_lines.append(
                    f"            cached = self.{cache_attr}"
                )
                dec_lines.append("            if cached is None:")
                dec_lines.append(
                    f"                cached = {child_dec_name}(self.buffer, self.position_ptr, 0, "
                    f"{child_layout.block_length}, self.acting_version)"
                )
                dec_lines.append(f"                self.{cache_attr} = cached")
                dec_lines.append("            else:")
                dec_lines.append(
                    "                cached.reset("
                    f"self.buffer, self.position_ptr, 0, {child_layout.block_length}, "
                    "self.acting_version)"
                )
                dec_lines.append("            return cached")
            dec_lines.append("        position = self.position_ptr.value")
            dec_lines.append("        if BOUNDS_CHECKS_ENABLED:")
            dec_lines.append(
                f"            ensure_capacity(self.buffer, position, {child_dim_size})"
            )
            dec_lines.append(
                f"        block_length = {child_block_struct}.unpack_from(self.buffer, position)[0]"
            )
            dec_lines.append(
                f"        count = {child_count_struct}.unpack_from("
                f"self.buffer, position + {PRIMITIVE_SIZE[child_block_type]})[0]"
            )
            dec_lines.append(f"        self.position_ptr.value = position + {child_dim_size}")
            dec_lines.append(f"        cached = self.{cache_attr}")
            dec_lines.append("        if cached is None:")
            dec_lines.append(
                f"            cached = {child_dec_name}("
                "self.buffer, self.position_ptr, count, block_length, self.acting_version)"
            )
            dec_lines.append(f"            self.{cache_attr} = cached")
            dec_lines.append("        else:")
            dec_lines.append(
                "            cached.reset("
                "self.buffer, self.position_ptr, count, block_length, self.acting_version)"
            )
            dec_lines.append("        return cached")
            dec_lines.append("")
        elif child.kind == "data":
            _emit_data_accessor(dec_lines, schema=schema, field=child, encoder=False)

    return "\n".join(enc_lines), "\n".join(dec_lines)


def _emit_composite_codec(
    schema: SchemaDef,
    type_def: TypeDef,
    *,
    encoder: bool,
    pythonic_properties: bool,
) -> str:
    suffix = "Encoder" if encoder else "Decoder"
    class_label = f"{class_name(type_def.name)}{suffix}"
    method_names: list[str] = []
    prop_specs: list[PropertySpec] = []
    cache_attrs: list[str] = []
    for member_name, type_name, _, _ in _composite_member_layout(schema, type_def):
        field = FieldDef(name=member_name, id=-1, kind="field", type_name=type_name)
        resolved = _resolve_type(schema, type_name)
        if resolved.kind == "primitive" and resolved.length > 1:
            method = _method_name(member_name)
            method_names.append(method)
            if encoder:
                method_names.append(f"{method}_set")
                if resolved.primitive_type == "char":
                    method_names.append(f"{method}_set_str")
            if resolved.primitive_type == "char":
                method_names.append(f"{method}_as_str")
        else:
            method_names.extend(_field_accessor_method_names(schema, field, encoder=encoder))
            if resolved.kind == "composite":
                cache_attrs.append(_cache_attr(_method_name(member_name)))
            if pythonic_properties:
                prop = _property_spec_for_field(schema, field, encoder=encoder)
                if prop is not None:
                    prop_specs.append(prop)
    _assert_no_method_collisions(
        method_names,
        class_label=class_label,
        reserved={"__init__", "reset", "fields", "_fields"},
    )
    access = "writable encoder" if encoder else "read-only decoder"
    composite_description = _description_or_default(
        type_def.description,
        f"Generated SBE composite `{type_def.name}`.",
    )
    composite_length = _resolve_type(schema, type_def.name).encoded_length
    composite_doc = (
        f"{composite_description}\n\nThis is a reusable {access} flyweight over "
        f"caller-owned storage; encoded length {composite_length} bytes."
    )

    lines = [
        f"class {class_label}:",
        f"    {composite_doc!r}",
        "    def __init__(self, buffer, offset=0, acting_version=SCHEMA_VERSION):",
        f"        \"\"\"Bind this composite {access} to `buffer` at `offset`.\"\"\"",
        f"        self.buffer = to_memoryview(buffer, writable={str(encoder)})",
        "        self.offset = offset",
        "        self.acting_version = acting_version",
        "        self._fields = None",
        *[f"        self.{attr} = None" for attr in cache_attrs],
        "",
        "    def reset(self, buffer, offset=0, acting_version=SCHEMA_VERSION):",
        f"        \"\"\"Rebind this composite {access} and return it for reuse.\"\"\"",
        f"        self.buffer = to_memoryview(buffer, writable={str(encoder)})",
        "        self.offset = offset",
        "        self.acting_version = acting_version",
        "        return self",
        "",
    ]
    if pythonic_properties:
        _emit_fields_facade(lines, prop_specs)
    for name, type_name, member_len, member_offset in _composite_member_layout(schema, type_def):
        field = FieldDef(name=name, id=-1, kind="field", type_name=type_name)
        resolved = _resolve_type(schema, type_name)
        if resolved.kind == "primitive" and resolved.length > 1:
            resolved_len = resolved.length * member_len
            _emit_primitive_array_accessor(
                lines,
                field=field,
                type_name=type_name,
                method=_method_name(name),
                offset_expr=f"self.offset + {member_offset}",
                primitive_type=resolved.primitive_type or "uint8",
                length=resolved_len,
                meta=FieldMeta(0, "required", None, None, None, None),
                encoder=encoder,
            )
        else:
            _emit_field_accessor(
                lines,
                schema=schema,
                field=field,
                offset_expr=f"self.offset + {member_offset}",
                base_expr="self.offset",
                encoder=encoder,
                owner_prefix=class_name(type_def.name),
            )
    return "\n".join(lines)


def _emit_message_codec(
    schema: SchemaDef,
    message: MessageDef,
    *,
    encoder: bool,
    header_size: int,
    nested_code: list[str],
    pythonic_properties: bool,
) -> str:
    suffix = "Encoder" if encoder else "Decoder"
    class_label = f"{class_name(message.name)}{suffix}"
    layout = _container_layout(schema, message.fields)
    method_names: list[str] = []
    prop_specs: list[PropertySpec] = []
    cache_attrs: list[str] = []
    for field, _ in layout.fixed_fields:
        method_names.extend(_field_accessor_method_names(schema, field, encoder=encoder))
        if field.type_name is not None:
            resolved = _resolve_type(schema, field.type_name)
            if resolved.kind == "composite":
                cache_attrs.append(_cache_attr(_method_name(field.name)))
        if pythonic_properties:
            prop = _property_spec_for_field(schema, field, encoder=encoder)
            if prop is not None:
                prop_specs.append(prop)
    for field in message.fields:
        if field.kind in {"group", "data"}:
            method_names.extend(_field_accessor_method_names(schema, field, encoder=encoder))
            if field.kind == "group":
                cache_attrs.append(_cache_attr(_method_name(field.name)))
    reserved = {"__init__", "rewind", "fields", "_fields"}
    if encoder:
        reserved.update({"wrap_and_apply_header"})
    else:
        reserved.update({"wrap"})
    _assert_no_method_collisions(method_names, class_label=class_label, reserved=reserved)
    fixed_block_length = (
        layout.block_length if message.block_length == 0 else message.block_length
    )
    message_description = _description_or_default(
        message.description,
        f"Generated SBE message `{message.name}`.",
    )
    direction = "encoder" if encoder else "decoder"
    message_doc = (
        f"{message_description}\n\nReusable zero-copy {direction} flyweight. "
        f"Template ID {message.id}; schema ID {schema.id}; schema version {schema.version}; "
        f"fixed block length {fixed_block_length} bytes.\n\nFixed fields support random "
        "access. Repeating groups and variable data share a cursor and must be consumed "
        "in schema order."
    )

    lines = [
        f"class {class_label}:",
        f"    {message_doc!r}",
        f"    TEMPLATE_ID = {message.id}",
        f"    SCHEMA_ID = {schema.id}",
        f"    SCHEMA_VERSION = {schema.version}",
        f"    BLOCK_LENGTH = {fixed_block_length}",
        "",
    ]
    if encoder:
        lines.extend(
            [
                "    @classmethod",
                "    def wrap_and_apply_header(cls, buffer, offset=0):",
                "        \"\"\"Write the SBE header and return an encoder over `buffer`.\"\"\"",
                "        target = to_memoryview(buffer, writable=True)",
                f"        ensure_capacity(target, offset, {header_size} + cls.BLOCK_LENGTH)",
                "        header = MessageHeaderEncoder(target, offset, cls.SCHEMA_VERSION)",
                "        header.blockLength_set(cls.BLOCK_LENGTH)",
                "        header.templateId_set(cls.TEMPLATE_ID)",
                "        header.schemaId_set(cls.SCHEMA_ID)",
                "        header.version_set(cls.SCHEMA_VERSION)",
                "        return cls(",
                f"            target, offset + {header_size}, cls.BLOCK_LENGTH,",
                "            cls.SCHEMA_VERSION",
                "        )",
                "",
            ]
        )
    else:
        lines.extend(
            [
                "    @classmethod",
                "    def wrap(",
                "        cls, buffer, offset=0, *, with_header=True,",
                "        acting_block_length=None, acting_version=None",
                "    ):",
                "        \"\"\"Return a decoder, validating the SBE header by default.\"\"\"",
                "        if with_header:",
                "            header = MessageHeaderDecoder(buffer, offset, cls.SCHEMA_VERSION)",
                "            template_id = int(header.templateId())",
                "            schema_id = int(header.schemaId())",
                "            if template_id != cls.TEMPLATE_ID:",
                "                raise HeaderValidationError(",
                "                    f'wrong template id: expected {cls.TEMPLATE_ID}, '",
                "                    f'got {template_id}'",
                "                )",
                "            if schema_id != cls.SCHEMA_ID:",
                "                raise HeaderValidationError(",
                "                    f'wrong schema id: expected {cls.SCHEMA_ID}, '",
                "                    f'got {schema_id}'",
                "                )",
                "            if acting_block_length is None:",
                "                acting_block_length = int(header.blockLength())",
                "            if acting_version is None:",
                "                acting_version = int(header.version())",
                f"            base = offset + {header_size}",
                "        else:",
                "            base = offset",
                "        if acting_block_length is None:",
                "            acting_block_length = cls.BLOCK_LENGTH",
                "        if acting_version is None:",
                "            acting_version = cls.SCHEMA_VERSION",
                "        return cls(buffer, base, acting_block_length, acting_version)",
                "",
            ]
        )

    lines.extend(
        [
            "    def __init__(self, buffer, offset=0, acting_block_length=0, acting_version=0):",
            f"        \"\"\"Bind this message {direction} to caller-owned `buffer`.\"\"\"",
            f"        self.buffer = to_memoryview(buffer, writable={str(encoder)})",
            "        self.offset = offset",
            "        self.acting_block_length = int(acting_block_length)",
            "        self.acting_version = int(acting_version)",
            "        self.position_ptr = PositionPointer(offset + self.acting_block_length)",
            "        self._fields = None",
            *[f"        self.{attr} = None" for attr in cache_attrs],
            "",
            "    def rewind(self):",
            "        \"\"\"Reset the shared cursor to the fixed-block end.\"\"\"",
            "        self.position_ptr.value = self.offset + self.acting_block_length",
            "        return self.position_ptr.value",
            "",
        ]
    )
    if pythonic_properties:
        _emit_fields_facade(lines, prop_specs)

    for field, offset in layout.fixed_fields:
        _emit_field_accessor(
            lines,
            schema=schema,
            field=field,
            offset_expr=f"self.offset + {offset}",
            base_expr="self.offset",
            encoder=encoder,
            owner_prefix=class_name(message.name),
        )

    for field in message.fields:
        if field.kind == "group":
            enc_group, dec_group = _emit_group_codecs(
                schema,
                prefix=class_name(message.name),
                group_field=field,
                nested_code=nested_code,
                pythonic_properties=pythonic_properties,
            )
            nested_code.extend([enc_group, "", dec_group, ""])
            group_enc_name = _group_class_name(class_name(message.name), field.name, encoder=True)
            group_dec_name = _group_class_name(class_name(message.name), field.name, encoder=False)
            dim_block_type, dim_count_type, _, dim_size = _dimension_spec(
                schema, field.type_name or ""
            )
            dim_block_struct = _struct_symbol(dim_block_type)
            dim_count_struct = _struct_symbol(dim_count_type)
            child_layout = _container_layout(schema, field.children)
            method = _method_name(field.name)
            cache_attr = _cache_attr(method)
            if field.type_name is None:
                raise ValueError("group missing dimension type")
            group_meta = _field_meta(schema, field, schema.types_by_name[field.type_name])
            if encoder:
                lines.append(f"    def {method}_begin(self, count):")
                _append_docstring(
                    lines,
                    f"Begin `{field.name}` with `count` entries and return its reusable "
                    f"encoder iterator.\n\n"
                    f"{_field_context(field, field.type_name, group_meta)}\n\n"
                    "Writing or iterating entries advances the shared message cursor.",
                )
                if group_meta.since_version > 0:
                    lines.append(f"        if self.acting_version < {group_meta.since_version}:")
                    lines.append(
                        "            raise ValueError('field not present in acting version')"
                    )
                lines.append("        position = self.position_ptr.value")
                lines.append("        if BOUNDS_CHECKS_ENABLED:")
                lines.append(f"            ensure_capacity(self.buffer, position, {dim_size})")
                lines.append(
                    f"        encoded_block_length = {dim_block_struct}.pack("
                    f"{child_layout.block_length})"
                )
                lines.append(
                    f"        encoded_count = {dim_count_struct}.pack(count)"
                )
                lines.append(
                    f"        self.buffer[position:position + "
                    f"{PRIMITIVE_SIZE[dim_block_type]}] = encoded_block_length"
                )
                lines.append(
                    f"        self.buffer[position + {PRIMITIVE_SIZE[dim_block_type]}:"
                    f"position + {dim_size}] = encoded_count"
                )
                lines.append(f"        self.position_ptr.value = position + {dim_size}")
                lines.append(f"        cached = self.{cache_attr}")
                lines.append("        if cached is None:")
                lines.append(
                    f"            cached = {group_enc_name}("
                    "self.buffer, self.position_ptr, count, self.acting_version)"
                )
                lines.append(f"            self.{cache_attr} = cached")
                lines.append("        else:")
                lines.append(
                    "            cached.reset("
                    "self.buffer, self.position_ptr, count, self.acting_version)"
                )
                lines.append("        return cached")
                lines.append("")
            else:
                lines.append(f"    def {method}(self):")
                _append_docstring(
                    lines,
                    f"Return the reusable decoder iterator for `{field.name}` and advance "
                    f"the shared cursor.\n\n"
                    f"{_field_context(field, field.type_name, group_meta)}\n\n"
                    "Consume each entry before advancing; entry flyweights are reused.",
                )
                if group_meta.since_version > 0:
                    lines.append(f"        if self.acting_version < {group_meta.since_version}:")
                    lines.append(
                        f"            cached = self.{cache_attr}"
                    )
                    lines.append("            if cached is None:")
                    lines.append(
                        f"                cached = {group_dec_name}("
                        "self.buffer, self.position_ptr, 0, "
                        f"{child_layout.block_length}, self.acting_version)"
                    )
                    lines.append(f"                self.{cache_attr} = cached")
                    lines.append("            else:")
                    lines.append(
                        "                cached.reset("
                        f"self.buffer, self.position_ptr, 0, {child_layout.block_length}, "
                        "self.acting_version)"
                    )
                    lines.append("            return cached")
                lines.append("        position = self.position_ptr.value")
                lines.append("        if BOUNDS_CHECKS_ENABLED:")
                lines.append(f"            ensure_capacity(self.buffer, position, {dim_size})")
                lines.append(
                    f"        block_length = {dim_block_struct}.unpack_from("
                    "self.buffer, position)[0]"
                )
                lines.append(
                    f"        count = {dim_count_struct}.unpack_from("
                    f"self.buffer, position + {PRIMITIVE_SIZE[dim_block_type]})[0]"
                )
                lines.append(f"        self.position_ptr.value = position + {dim_size}")
                lines.append(f"        cached = self.{cache_attr}")
                lines.append("        if cached is None:")
                lines.append(
                    f"            cached = {group_dec_name}("
                    "self.buffer, self.position_ptr, count, block_length, self.acting_version)"
                )
                lines.append(f"            self.{cache_attr} = cached")
                lines.append("        else:")
                lines.append(
                    "            cached.reset("
                    "self.buffer, self.position_ptr, count, block_length, self.acting_version)"
                )
                lines.append("        return cached")
                lines.append("")
        elif field.kind == "data":
            _emit_data_accessor(lines, schema=schema, field=field, encoder=encoder)

    return "\n".join(lines)


def emit_module(
    ir: IrSchema,
    module_name: str,
    *,
    pythonic_properties: bool = True,
) -> str:
    """Emit generated Python module text from canonical IR.

    ``pythonic_properties`` is retained for source compatibility. Property
    facades are always emitted where applicable so generated modules expose one
    consistent API.
    """

    del pythonic_properties
    emit_properties = True
    schema = schema_view_from_ir(ir)
    header_type = schema.types_by_name[schema.header_type]
    header_size = _resolve_type(schema, schema.header_type).encoded_length
    module_doc = (
        f"Generated SBE codecs for package `{schema.package_name}`.\n\n"
        f"Schema ID {schema.id}; schema version {schema.version}; byte order "
        f"`{schema.byte_order}`. Generated by pysbe from canonical IR; do not edit "
        "this file by hand."
    )
    parts = [
        repr(module_doc),
        "",
        "from __future__ import annotations",
        "",
        "from enum import IntEnum, IntFlag",
        "import struct",
        "from typing import Self",
        "",
        "import numpy as np",
        "",
        "from pysbe.runtime import (",
        "    BOUNDS_CHECKS_ENABLED,",
        "    HeaderValidationError,",
        "    PositionPointer,",
        "    ensure_capacity,",
        "    read_vardata_fast,",
        "    to_memoryview,",
        "    view_primitive_array,",
        "    write_vardata_fast,",
        ")",
        "",
        f"BYTE_ORDER = {schema.byte_order!r}",
        f"SCHEMA_ID = {schema.id}",
        f"SCHEMA_VERSION = {schema.version}",
        f"HEADER_SIZE = {header_size}",
        "STRUCT_PREFIX = '<' if BYTE_ORDER == 'littleEndian' else '>'",
    ]
    for primitive_type, code in STRUCT_CODE.items():
        parts.append(f"{_struct_symbol(primitive_type)} = struct.Struct(STRUCT_PREFIX + {code!r})")
    parts.extend(
        [
        "",
        _emit_enum_and_set_types(schema).rstrip(),
        ]
    )

    composite_types = [
        type_def
        for type_def in schema.types_by_name.values()
        if type_def.kind == "composite" and type_def.name != schema.header_type
    ]

    parts.append(
        _emit_composite_codec(
            schema,
            header_type,
            encoder=True,
            pythonic_properties=emit_properties,
        )
    )
    parts.append("")
    parts.append(
        _emit_composite_codec(
            schema,
            header_type,
            encoder=False,
            pythonic_properties=emit_properties,
        )
    )
    parts.append("")
    for composite in sorted(composite_types, key=lambda item: item.name):
        parts.append(
            _emit_composite_codec(
                schema,
                composite,
                encoder=True,
                pythonic_properties=emit_properties,
            )
        )
        parts.append("")
        parts.append(
            _emit_composite_codec(
                schema,
                composite,
                encoder=False,
                pythonic_properties=emit_properties,
            )
        )
        parts.append("")

    nested_group_code: list[str] = []
    for message in schema.messages:
        parts.append(
            _emit_message_codec(
                schema,
                message,
                encoder=True,
                header_size=header_size,
                nested_code=nested_group_code,
                pythonic_properties=emit_properties,
            )
        )
        parts.append("")
        parts.append(
            _emit_message_codec(
                schema,
                message,
                encoder=False,
                header_size=header_size,
                nested_code=nested_group_code,
                pythonic_properties=emit_properties,
            )
        )
        parts.append("")

    if nested_group_code:
        parts.extend(nested_group_code)

    body = "\n".join(item for item in parts if item is not None).rstrip() + "\n"
    return f"# module: {module_name}\n# package: {schema.package_name}\n{body}"
