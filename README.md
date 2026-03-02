# pysbe

`pysbe` is a Python implementation of Simple Binary Encoding (SBE) focused on:

- idiomatic Python APIs,
- high performance via flyweight access patterns,
- strong NumPy interoperability.

This repository currently contains **Phase 0-7 foundations**:

- package structure,
- CLI entry points,
- parser + validation model,
- IR model, generator, and traversal helpers,
- runtime buffer/primitive/flyweight foundations with NumPy zero-copy adapters,
- IR-driven Python code emission including groups, nested groups, var-data, and version gating,
- Java cross-language interop workflow and fixture parity integration test,
- benchmark harness with baseline regression guardrails,
- fixture management utilities,
- lint/test/type-check tooling.

## Development Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -U pip
python -m pip install -e .[dev]
```

## Commands

```bash
# run tests
python -m pytest

# lint
python -m ruff check .

# type-check
python -m mypy src

# cli help
python -m pysbe --help

# run benchmarks
python benchmarks/run_benchmarks.py
python scripts/check_perf_regression.py \
  --baseline benchmarks/results/baseline.json \
  --current benchmarks/results/latest.json \
  --max-regression-factor 1.35
```

## CLI (Phase 0)

```bash
python -m pysbe generate schema.xml -o generated/
python -m pysbe generate schema.xml -o generated/ --pythonic-properties
python -m pysbe generate-ir schema.xml
python -m pysbe fixtures init
python -m pysbe fixtures list
python -m pysbe fixtures import-schema path/to/schema.xml
python -m pysbe fixtures import-java path/to/fixture.bin
```

`--pythonic-properties` adds an opt-in facade for scalar fields:
- read via `codec.fields.fieldName`
- write via `codec.fields.fieldName = value` (encoder, non-constant fields only)
