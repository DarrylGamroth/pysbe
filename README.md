# pysbe

`pysbe` is a Python implementation of Simple Binary Encoding (SBE) with:
- generated flyweight codecs,
- high-performance buffer access,
- NumPy-friendly fixed-array handling.

Codecs are generated from an SBE XML schema and operate directly on byte buffers.

## Development Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -U pip setuptools wheel
python -m pip install -e .[dev]
```

## Quick Start

```bash
# 1) Generate codecs from a schema
python -m pysbe generate tests/fixtures/schemas/java-interop.xml -o generated/
```

```python
# 2) Encode/decode with generated classes
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from pysbe.generate import generate

artifact = generate(
    schema_path=Path("tests/fixtures/schemas/java-interop.xml"),
    output_dir=Path("generated"),
)

spec = spec_from_file_location("Interop", artifact.output_path)
module = module_from_spec(spec)
assert spec is not None and spec.loader is not None
spec.loader.exec_module(module)

buffer = bytearray(128)
enc = module.InteropMessageEncoder.wrap_and_apply_header(buffer, 0)
enc.seqNum_set(1001)
enc.qty_set(25)
enc.price_set(-42)

dec = module.InteropMessageDecoder.wrap(buffer, 0)
assert dec.seqNum() == 1001
assert dec.qty() == 25
assert dec.price() == -42
```

## Optional Ergonomic Field Properties

```bash
# Generate codecs with property-style aliases
python -m pysbe generate tests/fixtures/schemas/java-interop.xml -o generated/ --pythonic-properties
```

With `--pythonic-properties`, generated codecs include `codec.fields.<name>` for scalar fixed fields:
- decoder read: `dec.fields.seqNum`
- encoder write: `enc.fields.seqNum = 1001`

The canonical API remains method-based (`field()` / `field_set(...)`) for stable, explicit hot-path usage.

## Wrapper Reuse (SBE-Style)

Generated codecs reuse wrapper objects by default on accessor calls (`engine()`, `legs()`, `legs_begin(...)`),
matching SBE flyweight style. You can also explicitly provide a wrapper to rebind:

```python
# Default accessor reuse (same object, re-wrapped)
engine_a = dec.engine()
engine_b = dec.engine()
assert engine_a is engine_b

# Composite reuse
engine_dec = module.EngineDecoder(buffer, 0)
engine = dec.engine_into(engine_dec)  # rebind existing wrapper

# Group reuse
legs_dec = module.TradeLegsDecoder(buffer, module.PositionPointer(0), 0, 0)
legs = dec.legs_into(legs_dec)  # rebind existing group cursor

# Encoder group reuse
legs_enc = module.TradeLegsEncoder(buffer, module.PositionPointer(0), 0)
legs = enc.legs_begin_into(2, legs_enc)
```

## CLI

```bash
python -m pysbe --help
python -m pysbe generate schema.xml -o generated/
python -m pysbe generate-ir schema.xml
python -m pysbe fixtures init
python -m pysbe fixtures list
python -m pysbe fixtures import-schema path/to/schema.xml
python -m pysbe fixtures import-java path/to/fixture.bin
```

## Development Commands

```bash
python -m pytest
python -m ruff check .
python -m mypy src
python benchmarks/run_benchmarks.py
python scripts/check_perf_regression.py \
  --baseline benchmarks/results/baseline.json \
  --current benchmarks/results/latest.json \
  --max-regression-factor 1.35
```
