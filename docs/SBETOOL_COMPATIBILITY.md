# SbeTool Compatibility Specification

Status: active

Baseline: `pysbe` Java-reference parity plan dated 2026-07-26

Applicable profile: SbeTool 1.39.0 compatibility

## Purpose and Authority

This document is the canonical source for `pysbe` compatibility requirements,
support boundaries, and capability-promotion rules. It governs implementers, test
authors, and release maintainers.

SbeTool 1.39.0 is the external compatibility oracle. `plan.md` owns delivery order
and temporary phase decomposition. `tests/compat/traceability.toml` owns lifecycle
state and evidence mappings. `tests/compat/matrix.toml` owns configuration coverage.

## Normative Language

The key words **MUST**, **MUST NOT**, **SHOULD**, **SHOULD NOT**, and **MAY** are to
be interpreted as described in BCP 14, RFC 2119 and RFC 8174, when and only when
they appear in all capitals.

## Reference Profile

- Repository: `https://github.com/aeron-io/simple-binary-encoding`
- Version and tag: `1.39.0`
- Commit: `e773b57cac6b2008ce30dd219a33de49766c6013`
- Fixture root: `sbe-tool/src/test/resources`
- XML fixture count: 83
- Java artifact: `uk.co.real_logic:sbe-all:1.39.0`
- Java compatibility environment: Linux with Java 17

The machine-readable reference metadata and artifact digest are maintained in
`tests/compat/UPSTREAM_SBETOOL.toml`.

## Scope

The profile covers SbeTool default-mode XML schema acceptance, the pinned relative
XInclude case, normalized Java IR compatibility, Java `.sbeir` input, deterministic
IR-driven Python code generation, bidirectional wire interoperability over the
maintained matrix, the generated Python API, performance guardrails, and release
artifacts.

The profile does not cover Java source formatting, DTO generation, Gradle
integration, Java-specific output managers, external-XSD validation, formal FIX
certification, network XInclude, XPointer, or XInclude fallback processing.

## Requirements

### SBE-REF-001 — Reproducible Java authority

CI and local compatibility tooling MUST use the exact SbeTool release, commit, fixture set, and JAR digest selected by this profile and fail when any selected reference input drifts.

Verification intent: inspect the manifest, verify the JAR digest and all 83 fixture
digests, exercise missing and changed inputs, and demonstrate the deliberate
reference-upgrade procedure on Linux with Java 17.

### SBE-XML-001 — Default XML acceptance parity

With default validation enabled, `pysbe` MUST match SbeTool's accept or reject decision for every XML fixture in the pinned upstream corpus.

Verification intent: run both implementations over all 83 fixtures and require an
empty acceptance nonconformance set before closing the XML gate.

### SBE-XML-002 — Local relative XInclude

File parsing with XInclude enabled MUST resolve the pinned local relative include to the same schema and IR as XInclude-aware SbeTool and reject cycles, missing files, network includes, and unsupported include forms deterministically.

Verification intent: compare the included schema and IR, then exercise nested local
paths and every named failure case without network access.

### SBE-XML-003 — Validation controls

The `validate`, `warnings_fatal`, and `suppress_warnings` controls MUST behave as documented without changing default SbeTool acceptance parity.

Verification intent: cover defaults, disabled validation, warning emission,
suppression, promotion, and combined options through the public API and CLI on every
supported Python version.

### SBE-IR-001 — Complete XML-derived IR

XML-derived `IrSchema` metadata and token streams MUST equal SbeTool-generated IR for every SbeTool-accepted pinned fixture except for explicitly documented semantics-preserving normalizations.

Verification intent: compare all schema metadata and token fields for the 70
accepted fixtures, require exact message-token offsets, and audit every approved
normalization.

### SBE-IR-002 — Safe Java IR input

`decode_ir` MUST decode valid Java `.sbeir` input into the same `IrSchema` as equivalent XML and reject unknown versions, truncation, malformed lengths, and invalid token streams without out-of-bounds access.

Verification intent: compare XML and file/bytes IR inputs, then truncate each frame
region and inject invalid versions, lengths, and token structure.

### SBE-CG-001 — One authoritative generation path

All production codec generation MUST consume validated `IrSchema`, and equivalent XML and Java `.sbeir` inputs MUST generate byte-identical deterministic Python source.

Verification intent: inspect production call paths, compare generated source from
both inputs, validate token failures, and generate/import representative and corpus
schemas on Python 3.11 through 3.13.

### SBE-WIRE-001 — Java-to-Python interoperability

Python codecs MUST decode SbeTool-generated payloads correctly for every covered row of the maintained wire matrix.

Verification intent: run Java-produced nominal, boundary, null, version, group,
variable-data, endian, truncated, and cursor-order cases declared by `CFG-WIRE-*`.

### SBE-WIRE-002 — Python-to-Java interoperability

Generated Java codecs MUST decode Python-produced payloads correctly for every covered row of the maintained wire matrix, with byte equality where SBE defines one canonical payload.

Verification intent: run Python-produced nominal and boundary cases, verify Java
values, reject overflow before mutation, and compare canonical bytes where
applicable.

### SBE-WIRE-003 — Header and version safety

Header-aware decoding MUST reject wrong template IDs, wrong schema IDs, and short headers, while absent versioned fields, groups, and variable data MUST return their defined not-present result without reading bytes or advancing the cursor.

Verification intent: cover valid and headerless wrapping, every mismatch and
truncation, and every field kind before, at, and after its `sinceVersion`.

### SBE-PY-001 — Python buffer and zero-copy contract

Generated codecs MUST accept the documented read-only and writable buffer-protocol surfaces, preserve zero-copy fixed-array and raw variable-data access, and reject incompatible, non-contiguous, read-only, or undersized encode targets clearly.

Verification intent: exercise `bytes`, `bytearray`, read-only and writable
`memoryview`, NumPy, and `mmap` where applicable, including contiguity, bounds,
lifetime, sharing, and endian behavior.

### SBE-PY-002 — Idiomatic typed API without wire loss

Generated APIs MUST provide the documented Python naming, `IntEnum`, `IntFlag`, strict schema-directed text, iterator, exception, typing, docstring, raw wire access, and fluent-setter behavior without hiding unknown or null wire values.

Verification intent: cover known, unknown, and null enums; flag combinations; raw
access; ASCII and UTF-8 boundaries; naming collisions; type checking; imports; and
generated documentation on Python 3.11 through 3.13.

### SBE-PY-003 — Pre-1.0 migration compatibility

When canonical Python names differ from currently documented generated names, generation MUST provide unambiguous compatibility aliases or an explicit release-note migration and fail rather than shadow another canonical, alias, runtime, or property name.

Verification intent: cover alias identity, every collision namespace, deprecation
documentation, and the selected removal policy.

### SBE-PERF-001 — Maintained performance envelope

On the designated benchmark environment, live CI measurements MUST remain within the approved per-scenario regression threshold and retain the zero-copy and wrapper-reuse invariants named by the benchmark contract.

Verification intent: separate setup and warmup, exercise every maintained scenario,
retain revision-scoped results, and require an explicit disposition for noisy or
failed runs and baseline promotion.

### SBE-DIST-001 — Installable and supportable distribution

Wheel and sdist artifacts MUST contain required license and compatibility documentation, install cleanly, expose the declared public API, and generate and import a working codec on every supported Python version.

Verification intent: inspect both artifact forms and run clean-environment API, CLI,
XML, `.sbeir`, license, notice, version, and unsupported-scope checks on Python 3.11
through 3.13.

## Capability Promotion

A requirement is complete only when its implementation state is `implemented`, its
evidence state is `verified` for every claimed surface and closure obligation, and
no blocking deviation or nonconformance remains.

A capability gate is complete only when every assigned requirement is complete and
its gate-level acceptance evidence passes for the delivered revision and claimed
environment. Passing tests, merged code, or a closed issue do not independently
promote a requirement, gate, or support claim.

Broad Java parity may be published only after every gate in
`tests/compat/traceability.toml` is complete. A narrower prerelease claim has to name
the completed gates and configuration rows that support it.

## Maintained Normalizations

The exhaustive IR differential applies only these reviewed normalizations:

- schema description is excluded because Java `.sbeir` frame version 0 does not
  serialize it;
- `types_by_name` is excluded from the signature because it is a deterministic
  index reconstructed from the fully compared header and message token streams;
- IEEE NaN primitive values compare by semantic NaN identity.

All serialized token fields, including message and nested offsets, compare exactly.

## Current Claim

The parity implementation is complete for the maintained profile. Local diagnostics
on Java 21 show 83/83 XML decisions and 70/70 accepted IR streams matching, while
bidirectional Java wire fixtures cover the maintained primitive, endian, group,
variable-data, enum, set, array, version, and canonical-byte cases. Public release
promotion remains conditional on the same gates producing retained Java 17 and
Python 3.11–3.13 CI evidence for the delivered revision.
