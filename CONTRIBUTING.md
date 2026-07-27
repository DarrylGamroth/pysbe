# Contributing

Use Python 3.11 or newer and install `.[dev]`. Before submitting a change, run:

```bash
python -m ruff check src tests scripts
python -m mypy src
python -m pytest
python scripts/check_compat_metadata.py
```

Changes to XML, IR, code generation, or wire behavior must identify affected
`SBE-*` requirements and `CFG-*` rows in the pull-request template. Reference
checks use exactly SbeTool 1.39.0, the commit and JAR digest recorded in
`tests/compat/UPSTREAM_SBETOOL.toml`, and Java 17 in CI.

Do not add a compatibility exception for a regression. The acceptance ledger is
empty; new Java/Python decision or IR differences fail CI. Add focused tests first,
then update the maintained traceability and matrix records to match the evidence.

Performance changes should use the committed benchmark procedure. Promote a new
baseline only after repeated measurements on the designated CI environment and
record why the change is intentional.
