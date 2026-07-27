# pysbe

[![CI](https://github.com/DarrylGamroth/pysbe/actions/workflows/ci.yml/badge.svg)](https://github.com/DarrylGamroth/pysbe/actions/workflows/ci.yml)
[![codecov](https://codecov.io/gh/DarrylGamroth/pysbe/branch/main/graph/badge.svg)](https://app.codecov.io/gh/DarrylGamroth/pysbe)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)

A high-performance Python implementation of
[Simple Binary Encoding (SBE)](https://github.com/aeron-io/simple-binary-encoding)
for low-latency messaging.

## Overview

`pysbe` generates typed Python flyweight codecs from SBE XML schemas or
Java-produced `.sbeir` files. Generated codecs operate directly on caller-owned
buffers and avoid materializing message object graphs. Fixed arrays use NumPy
views, raw variable data uses `memoryview`, enums use `IntEnum`, and SBE bit sets
use `IntFlag`.

XML parsing and Java IR decoding converge on one canonical IR before code
generation. Equivalent XML and `.sbeir` inputs therefore generate byte-identical
Python source.

## Features

- **Java interoperability**: Bidirectional wire tests against SbeTool 1.39.0
- **SBE schema support**: Messages, composites, repeating and nested groups,
  variable data, enums, sets, constants, optional fields, and explicit offsets
- **Schema evolution**: Message headers, `sinceVersion`, acting block length, and
  acting version
- **Python buffers**: `bytes`, `bytearray`, contiguous `memoryview`, NumPy arrays,
  and `mmap`
- **Zero-copy views**: NumPy fixed arrays and `memoryview` variable data
- **Typed values**: `IntEnum`, `IntFlag`, raw integer access, type hints, and
  schema-derived docstrings
- **Hybrid Python API**: Canonical SBE methods with fluent setters plus a lazy
  scalar `codec.fields` property facade
- **Strict text handling**: Schema-directed ASCII and UTF-8 conversion without
  silent truncation
- **Byte order**: Little-endian and big-endian schemas

## Installation

Python 3.11 or newer is required. Install this repository directly:

```bash
python -m pip install "git+https://github.com/DarrylGamroth/pysbe.git"
```

For development:

```bash
git clone https://github.com/DarrylGamroth/pysbe.git
cd pysbe
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

The `pysbe` project currently published on PyPI is an unrelated legacy project.
Do not use `pip install pysbe` for this repository until the distribution name is
resolved.

## Usage

The examples below use the repository's
[`java-wire-matrix.xml`](tests/fixtures/schemas/java-wire-matrix.xml) schema. Replace
that path with your own schema in an application.

### Generate a Python module

Generate codecs ahead of time and import the generated module like ordinary
application code:

```bash
pysbe generate \
  tests/fixtures/schemas/java-wire-matrix.xml \
  --output-dir generated \
  --module-name MarketData
```

This creates `generated/MarketData.py`. Add an empty `generated/__init__.py` if the
directory is part of a regular Python package, then import from it normally:

```python
from generated.MarketData import Flags, OrderDecoder, OrderEncoder, Side
```

File-based generation keeps startup predictable, makes generated code reviewable,
and gives editors and type checkers a stable module to inspect.

Generated modules, enums, codecs, groups, fields, and helper methods carry
schema-aware docstrings for IDE hover, `help()`, `inspect`, and documentation
generators:

```python
from inspect import getdoc

from generated.MarketData import OrderDecoder

help(OrderDecoder)
print(getdoc(OrderDecoder.items))
print(getdoc(OrderDecoder.text_as_str))
```

Field documentation includes the original SBE name and ID, referenced type,
presence, `sinceVersion`, schema description, view mutability, cursor effects, and
unknown-value behavior where applicable.

### Encode a message

```python
from generated.MarketData import Flags, OrderEncoder, Side

buffer = bytearray(512)
encoder = OrderEncoder.wrap_and_apply_header(buffer)

(
    encoder.sequence_set(0x1122334455667788)
    .side_set(Side.BUY)
    .flags_set(Flags.URGENT | Flags.HIDDEN)
    .code_set_str("AB")
    .future_set(4_000_000_000)
)

items = encoder.items_begin(2)
next(items).quantity_set(-7).note_set("first")
next(items).quantity_set(42).note_set("second")

encoder.text_set("héllo")

# The cursor is the first byte after the encoded message.
encoded_end = encoder.position_ptr.value
payload = bytes(memoryview(buffer)[:encoded_end])
```

Generated scalar, array, text, enum, and set setters return the encoder, so normal
fixed-field setup can be chained. Group entry wrappers are iterators: use
`next(group)` and write each entry's variable data before advancing to the next
entry.

### Decode a message

```python
from generated.MarketData import Flags, OrderDecoder, Side

decoder = OrderDecoder.wrap(payload)

assert decoder.sequence() == 0x1122334455667788
assert decoder.side() is Side.BUY
assert decoder.flags() == Flags.URGENT | Flags.HIDDEN
assert decoder.flags_has(Flags.URGENT)
assert decoder.code_as_str() == "AB"
assert decoder.future() == 4_000_000_000

decoded_items = [
    (item.quantity(), item.note_as_str())
    for item in decoder.items()
]
assert decoded_items == [(-7, "first"), (42, "second")]
assert decoder.text_as_str() == "héllo"
```

Header-aware decoding is the default. `OrderDecoder.wrap(payload)` verifies the
message template ID and schema ID before exposing fields.

Repeating groups and variable data share a stateful SBE cursor. Consume them in
schema order. Group entries are reusable flyweights, so copy any values that must
outlive the current iteration.

### Enums, sets, and forward compatibility

Known enum values are returned as generated `IntEnum` members. Unknown future
values remain available as integers instead of being discarded:

```python
side = decoder.side()       # Side | int
wire_side = decoder.side_raw()

encoder.side_set(Side.SELL)
encoder.side_set_raw(99)
```

SBE sets are generated as `IntFlag`, so standard flag operations work:

```python
flags = Flags.URGENT | Flags.HIDDEN
encoder.flags_set(flags)

is_urgent = bool(decoder.flags() & Flags.URGENT)
assert is_urgent
```

### Text and raw variable data

Text helpers use the schema's declared character encoding:

```python
encoder.code_set_str("AB")   # fixed-length US-ASCII, NUL padded
encoder.text_set("héllo")    # variable-length UTF-8

code = decoder.code_as_str()
text = decoder.text_as_str()
```

Invalid text and values that exceed a fixed field are rejected. For zero-copy
processing, use the raw accessors:

```python
raw_code = decoder.code()  # read-only NumPy uint8 view

decoder.rewind()
for item in decoder.items():
    item.note()             # consume each entry's variable data
raw_text = decoder.text()   # read-only memoryview
```

Calling a variable-data accessor advances the shared cursor. Call either the raw
or string accessor for a field, not both, unless the decoder has been rewound and
the preceding groups have been consumed again.

### Fixed arrays and optional values

Fixed primitive arrays are NumPy views over the message buffer. The following
accessors are generated for a three-element array and an optional integer:

```python
encoder.arrayValue_set([1, 32_768, 65_534])
encoder.optionalValue_set(None)

values = decoder.arrayValue()          # numpy.ndarray, no payload copy
optional = decoder.optionalValue_or_none()
is_null = decoder.optionalValue_is_null()
```

Array setters require exactly the schema length. Decoder array views are
read-only; encoder array views are writable.

### Headerless payloads and schema versions

When an outer transport has already consumed the SBE header, make the headerless
mode explicit and provide its routing metadata:

```python
from generated.MarketData import HEADER_SIZE, OrderDecoder

decoder = OrderDecoder.wrap(
    payload,
    offset=HEADER_SIZE,
    with_header=False,
    acting_block_length=OrderDecoder.BLOCK_LENGTH,
    acting_version=OrderDecoder.SCHEMA_VERSION,
)
```

Generated accessors honor `sinceVersion`. Fields absent from the acting version
return their defined not-present value without reading beyond the older block or
moving the variable-length cursor.

### Buffer choices

Decoders accept contiguous buffer-protocol objects:

```python
decoder_from_bytes = OrderDecoder.wrap(payload)
decoder_from_bytearray = OrderDecoder.wrap(bytearray(payload))
decoder_from_view = OrderDecoder.wrap(memoryview(payload))
```

Encoders require writable, contiguous storage such as `bytearray`, a writable
`memoryview`, a compatible NumPy `uint8` array, or writable `mmap`. The caller owns
the storage and its lifetime. Use `bytes(...)` only when an owned copy is required
for a transport or queue.

### Property facade

The method API is the canonical, explicit hot-path interface. Generated codecs
with scalar fixed fields also provide a lazy property facade for applications
that prefer attribute-style access:

```python
encoder.fields.sequence = 1001
encoder.fields.side = Side.BUY

sequence = decoder.fields.sequence
side = decoder.fields.side
```

The facade object is created only on first access. It covers scalar fixed fields
and delegates to the same canonical methods. Groups, composites, arrays, and
variable data retain their explicit accessors because their cursor, wrapper, and
view semantics are significant.

## Generation APIs

### Generate programmatically

```python
from pathlib import Path

from pysbe import generate

artifact = generate(
    schema_path=Path("schema.xml"),
    output_dir=Path("generated"),
    module_name="MarketData",
    warnings_fatal=True,
    overwrite=True,
)

print(artifact.output_path)
```

### Generate from Java IR

Java-produced `.sbeir` files use the same code-generation pipeline:

```bash
pysbe generate schema.sbeir \
  --output-dir generated \
  --module-name MarketData
```

```python
from pysbe import generate_from_sbeir

artifact = generate_from_sbeir(
    "schema.sbeir",
    "generated",
    module_name="MarketData",
    overwrite=True,
)
```

`pysbe` decodes `.sbeir` but does not currently serialize IR files.

### Inspect canonical IR

```python
from pathlib import Path

from pysbe import decode_ir, generate_ir, parse_schema

xml_ir = generate_ir(parse_schema(Path("schema.xml")))
java_ir = decode_ir(Path("schema.sbeir"))

print(xml_ir.id, xml_ir.version)
print(sorted(xml_ir.messages_by_id))
```

For a compact JSON summary from XML:

```bash
pysbe generate-ir schema.xml --output schema-ir.json
```

## Validation and XInclude

Default generation applies the semantic validation used for SbeTool compatibility.
Warnings can be promoted or suppressed, and local relative XInclude resolution is
opt-in:

```bash
pysbe generate schema.xml --output-dir generated --warnings-fatal --overwrite
pysbe generate schema.xml --output-dir generated --suppress-warnings --overwrite
pysbe generate schema.xml --output-dir generated --xinclude --overwrite
```

`--no-validate` disables optional semantic validation passes for tooling workflows.
It does not disable XML well-formedness, required attributes, type resolution, or
memory-safety checks. Network includes, XPointer, and XInclude fallback processing
are intentionally unsupported.

## Performance

Generated codecs are mutable flyweights over caller-owned storage. For
allocation-sensitive paths:

- reuse input and output buffers;
- keep fixed arrays and raw variable data as views;
- avoid converting to `bytes` or `str` until ownership is required;
- consume groups and variable data once, in schema order;
- do not retain nested or group wrappers across another call to the same accessor.

Run the maintained benchmarks with:

```bash
python benchmarks/run_benchmarks.py
python scripts/check_perf_regression.py \
  --baseline benchmarks/results/baseline.json \
  --current benchmarks/results/latest.json \
  --max-regression-factor 1.35
```

## Testing

```bash
python -m pytest
python -m pytest --cov=pysbe --cov-report=term-missing
python -m ruff check .
python -m mypy src
python scripts/check_compat_metadata.py
```

Java compatibility checks require Java 17, the pinned SbeTool JAR, and the exact
upstream fixture checkout described in
[`tests/compat/README.md`](tests/compat/README.md).

## Binary compatibility

`pysbe` is tested against SbeTool 1.39.0:

- all 83 pinned XML acceptance decisions match;
- normalized IR matches for all 70 Java-accepted schemas;
- equivalent XML and Java `.sbeir` inputs generate byte-identical Python;
- Java-produced payloads decode in Python;
- Python-produced payloads decode with generated Java codecs;
- the maintained wire matrix covers primitive boundaries, both byte orders,
  optional and constant fields, arrays, enums, sets, groups, variable data,
  versions, and canonical byte equality.

See the
[`SbeTool compatibility specification`](docs/SBETOOL_COMPATIBILITY.md) for the
exact reference pin, evidence ledger, maintained normalizations, and explicit
support boundaries. This is an interoperability claim, not formal FIX
certification.

## Documentation

- [`Generated Python API`](docs/GENERATED_API.md)
- [`Architecture`](docs/ARCHITECTURE.md)
- [`SbeTool compatibility`](docs/SBETOOL_COMPATIBILITY.md)
- [`Contributing`](CONTRIBUTING.md)
- [`Changelog`](CHANGELOG.md)

## References

- [Real Logic Simple Binary Encoding](https://github.com/aeron-io/simple-binary-encoding)
- [FIX SBE specification](https://github.com/FIXTradingCommunity/fix-simple-binary-encoding)

## License

`pysbe` is licensed under the [Apache License 2.0](LICENSE). Copyright 2026
Rubus Technologies Inc.; see [NOTICE](NOTICE) for upstream SBE attribution.
