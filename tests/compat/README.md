# SbeTool Compatibility Tests

The Java reference is SbeTool 1.39.0. Julia is not part of the compatibility
toolchain.

## Prerequisites

- Python 3.11 or newer with `pysbe` installed in editable mode
- Java 17
- the `sbe-all-1.39.0.jar` Maven artifact
- a checkout of `simple-binary-encoding` at commit
  `e773b57cac6b2008ce30dd219a33de49766c6013`

The JAR and upstream fixture checkout are untrusted until the compatibility command
verifies them against `UPSTREAM_SBETOOL.toml` and `upstream-fixtures.sha256`.

## Commands

Validate the maintained metadata:

```bash
python scripts/check_compat_metadata.py
```

Run the acceptance differential:

```bash
python scripts/check_sbetool_compat.py \
  --resources-dir /path/to/simple-binary-encoding/sbe-tool/src/test/resources \
  --sbe-jar /path/to/sbe-all-1.39.0.jar
```

Write a structured result:

```bash
python scripts/check_sbetool_compat.py \
  --resources-dir /path/to/resources \
  --sbe-jar /path/to/sbe-all-1.39.0.jar \
  --report /tmp/pysbe-sbetool-result.json
```

The command succeeds only when the actual acceptance mismatch set exactly matches
the open baseline in `nonconformances.toml`. A newly introduced mismatch and a stale
entry for a resolved mismatch both fail. Remove a resolved nonconformance in the same
change that fixes it.

For local diagnostics on a machine without Java 17,
`--allow-java-version-mismatch` permits another JVM and records it in the report.
This is not reference evidence and CI deliberately does not use the override.

## Deliberate reference upgrades

A reference upgrade is a dedicated change. Update the version, tag, full commit,
artifact URL, Maven coordinate, Java version if applicable, and JAR digest in
`UPSTREAM_SBETOOL.toml`; regenerate `upstream-fixtures.sha256` from that exact
checkout; then rerun the full differential and reconcile every changed decision in
`nonconformances.toml`. Update the normative profile, matrix, traceability ledger,
CI pin, and wire/IR evidence in the same change. The metadata check must pass before
review, and the Java-version CI result is the promotion evidence.
