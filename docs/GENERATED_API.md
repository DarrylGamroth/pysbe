# Generated Python API

Generate from XML or Java IR:

```bash
pysbe generate schema.xml -o generated
pysbe generate schema.sbeir -o generated
```

Message encoders provide `wrap_and_apply_header`. Decoders use header-aware
`wrap` by default and reject the wrong template or schema ID. Headerless payloads
must be explicit:

```python
decoder = OrderDecoder.wrap(
    payload,
    offset,
    with_header=False,
    acting_block_length=block_length,
    acting_version=version,
)
```

Scalar setters return `self`, enabling fluent calls. Generated enum and set types
derive from `IntEnum` and `IntFlag`. A typed field accessor is paired with
`field_raw()` and encoders also expose `field_set_raw(value)`. Unknown future enum
values are returned as raw integers rather than being rejected.

Fixed arrays require exactly the schema length. Fixed text and variable text use
the declared character encoding with strict error handling; fixed text shorter
than its field is NUL padded, while overlong text is rejected.

Raw fixed arrays are NumPy views and raw variable data is a `memoryview`. Both
share memory with the caller's buffer. Nested codec and group accessors reuse
mutable wrappers; consume or copy values before calling the same accessor again.

Generated modules and public generated classes and methods include runtime
docstrings suitable for `help()`, `inspect.getdoc`, IDE hover, and documentation
generators. Field docstrings retain schema descriptions and identify the SBE name,
field ID, type, presence, and `sinceVersion`. Array, composite, group, and
variable-data accessors also document zero-copy mutability, wrapper reuse, and
shared-cursor effects.

Every codec with scalar fixed fields includes a lazy `codec.fields.name` property
facade. It delegates to the canonical accessors and is allocated only when first
used. Method-based accessors remain the stable, complete hot-path API; groups,
composites, arrays, variable data, conversions, and raw wire access remain explicit
methods.
