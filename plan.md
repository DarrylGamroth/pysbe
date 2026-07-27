# pysbe Java-Reference Parity Plan

Status: implemented and retired on 2026-07-26; maintained contracts live in `docs/`
Updated: 2026-07-26
Compatibility target: SbeTool 1.39.0

## 1. Context and Decision Summary

`pysbe` has a functioning generated-flyweight runtime, NumPy-backed fixed arrays,
repeating groups, variable data, version gating, Java wire smoke tests, and a
benchmark harness. Its current parser, Intermediate Representation (IR), validation,
and interoperability evidence cover only a subset of SBE.

A review against the XML resources vendored by `../SBE.jl` found:

- 82 XML resources tested, comprising the 79 pinned upstream SbeTool fixtures and
  three supplemental fixtures;
- SbeTool accepted 69 and rejected 13;
- `pysbe` accepted 44 and rejected 38 after IR generation;
- 27 acceptance decisions differed:
  - 26 schemas accepted by SbeTool were rejected by `pysbe`;
  - one invalid composite-offset schema rejected by SbeTool was accepted by
    `pysbe`.

That 82-file measurement is retained as historical discovery context. The subsequent
pre-implementation baseline used the official SbeTool 1.39.0 corpus: 83 XML fixtures,
of which SbeTool accepted 70 and `pysbe` accepted 45. It contained 27 decision
differences: 26 Java accepts/Python rejects and one Java rejects/Python accepts. The
three supplemental SBE.jl fixtures are not part of Java-reference CI.

All planned implementation phases are complete. The final local acceptance run matches
all 83 Java decisions (70 accepts and 13 rejects), matches all 70 accepted Java IR token
streams, produces identical generated Python source from XML-derived and Java-produced
IR, passes both Java-to-Python and Python-to-Java wire tests, and has zero recorded
nonconformances. Revision-scoped Java 17, Python 3.11-3.13, distribution, and performance
evidence is promoted only by the corresponding CI gates.

The project closed the gap with the following decisions:

1. **Java SbeTool is the compatibility oracle.** CI will compare `pysbe` directly
   with a pinned SbeTool release. Julia will not be required in CI.
2. **SBE.jl is an architectural and test-design reference only.** Useful ideas may
   be ported, but compatibility claims must be demonstrated against Java.
3. **Canonical IR becomes the internal boundary.** XML parsing and Java `.sbeir`
   decoding will produce the same complete `IrSchema`; Python code generation will
   consume only that IR.
4. **Wire semantics follow SBE; public ergonomics follow Python.** Generated codecs
   will use Python buffer-protocol objects, `memoryview`, NumPy views, `IntEnum`,
   `IntFlag`, iterators, context-appropriate exceptions, type hints, and explicit
   text conversion helpers.
5. **Compatibility claims remain evidence-bounded.** The project will publish a
   compatibility ledger that distinguishes verified, partially verified, and
   unsupported capabilities.

## 2. Goals

### 2.1 Compatibility goals

- Match SbeTool 1.39.0 default-mode accept/reject behavior for all 83 pinned
  upstream XML fixtures.
- Match SbeTool IR metadata and complete token streams for every schema accepted by
  both implementations, with only documented representation normalizations.
- Resolve the pinned relative-XInclude fixture with the same result as XInclude-aware
  SbeTool.
- Decode Java-produced `.sbeir` files and generate the same Python API as equivalent
  XML input.
- Decode SbeTool-produced payloads and produce payloads accepted by generated Java
  codecs across the supported feature matrix.
- Preserve correct version behavior for fixed fields, arrays, composites, enums,
  sets, groups, and variable data.

### 2.2 Python API goals

- Accept caller-owned writable and read-only buffer-protocol objects as appropriate.
- Keep fixed-array and raw variable-data access zero-copy.
- Represent generated enums with `enum.IntEnum` and sets with `enum.IntFlag`.
- Provide explicit raw integer access where needed for diagnostics and forward
  compatibility.
- Decode raw bytes to `str` only through explicit helpers that honor the schema's
  character encoding.
- Reject invalid or oversized text instead of silently dropping or truncating data.
- Keep the method-oriented hot-path API stable; provide the lazy `fields` property
  facade as a convenience layer.
- Reuse generated composite and group wrappers without changing cursor correctness.
- Emit useful type annotations and schema-derived docstrings in generated modules.

### 2.3 Engineering goals

- Make each parity claim reproducible locally and in CI.
- Keep generated source deterministic.
- Maintain Python 3.11, 3.12, and 3.13 support.
- Avoid adding a mandatory Java runtime dependency for installed users. Java is
  required only for compatibility development and CI.
- Preserve or improve the current benchmark baseline after correctness is established.
- Produce release artifacts with complete license and compatibility documentation.

## 3. Non-Goals

- Matching Java source formatting or Java generator class layout.
- Implementing Java-only DTO generation, Gradle integration, output managers, or
  every SbeTool command-line option.
- Requiring Julia or comparing against Julia-generated fixtures in CI.
- External-XSD validation. Semantic validation will match SbeTool default mode;
  unsupported external-XSD behavior will be documented.
- Formal FIX protocol certification.
- Materializing full Python object graphs in the codec hot path.
- Guaranteeing zero Python object allocation for every operation. The maintained
  contract is zero-copy buffer access and bounded wrapper reuse on selected paths.

## 4. Constraints and Compatibility Policy

### 4.1 Reference pin

The maintained reference will be recorded in a machine-readable manifest:

```toml
repository = "https://github.com/aeron-io/simple-binary-encoding"
version = "1.39.0"
tag = "1.39.0"
commit = "e773b57cac6b2008ce30dd219a33de49766c6013"
resource_path = "sbe-tool/src/test/resources"
fixture_count = 83
artifact_sha256 = "5c44ada658c7f02223d9db30ec0b419d31fe2663d9640ec7585feb16b339ef7a"
```

The manifest and vendored fixture hashes are part of the compatibility evidence.
Reference upgrades require a dedicated pull request that updates the pin, resource
manifest, acceptance results, IR results, wire fixtures, and compatibility ledger
together.

### 4.2 Validation modes

- `validate=True` matches SbeTool default semantic validation.
- `warnings_fatal=True` promotes reference warnings to errors.
- `suppress_warnings=True` hides emitted warnings without changing decisions.
- `validate=False` may parse intentionally incomplete schemas for tooling, but it
  must never be used by parity CI or normal generation defaults.
- Diagnostics do not need byte-for-byte Java wording, but must identify the same
  invalid construct and provide a stable schema path.

### 4.3 Compatibility and API stability

The package remains pre-1.0 while the IR and generated API are corrected. Necessary
breaking changes are permitted when they:

- remove silent data corruption;
- align wire behavior with SBE;
- replace incomplete placeholder APIs; or
- establish the canonical IR boundary.

Changes must be called out in release notes. Where practical, retain aliases or a
deprecation cycle for public names already documented in the README.

## 5. Stable Requirements and Baseline Traceability

The canonical normative source is now `docs/SBETOOL_COMPATIBILITY.md`; the
machine-readable lifecycle source is `tests/compat/traceability.toml`, and the
configuration coverage source is `tests/compat/matrix.toml`. This section remains a
planning synopsis and must be reconciled with those artifacts when requirements
change. IDs remain stable across edits and moves; an ID must be retired or
superseded explicitly rather than reused. Implementation and evidence states are
independent:

- implementation: `planned`, `partial`, or `implemented`;
- evidence: `missing`, `partial`, or `verified`.

A requirement is complete only when its implementation is `implemented`, its
evidence is `verified` for every claimed surface and closure obligation, and no
blocking deviation remains. The one-time review measurements in this plan establish
the baseline, but they are not maintained validation evidence.

### 5.1 Canonical parity requirements

| ID | Parent or rationale | Normative requirement | Owner and claimed surfaces | Closure obligations |
| --- | --- | --- | --- | --- |
| SBE-REF-001 | Reproducible Java authority | CI and local compatibility tooling shall use the exact SbeTool release, commit, fixture set, and JAR digest selected in section 4.1, and shall fail on reference drift. | Compatibility harness; Linux/Java 17 CI | nominal pin resolution, missing artifact, wrong digest, changed fixture, deliberate upgrade |
| SBE-XML-001 | SbeTool default-mode schema compatibility | With default validation, `pysbe` shall match SbeTool's accept/reject decision for every XML fixture in the pinned upstream corpus. | XML parser and validator; 83 pinned fixtures | accepted and rejected schemas, boundaries, duplicate/order/layout failures, stable diagnostics |
| SBE-XML-002 | File-based schema composition | File parsing with XInclude enabled shall resolve the pinned local relative include to the same schema and IR as XInclude-aware SbeTool, while rejecting cycles, missing files, network includes, and unsupported include forms deterministically. | XInclude resolver; local filesystem input | nominal relative include, nested relative path, cycle, missing file, unsupported/network form |
| SBE-XML-003 | Validation control contract | `validate`, `warnings_fatal`, and `suppress_warnings` shall change validation and reporting only as documented in section 4.2 without changing default SbeTool parity. | Parser public API and CLI; all supported Python versions | defaults, disabled validation, warning promotion, suppression, combined options |
| SBE-IR-001 | Complete schema semantics | XML-derived `IrSchema` metadata and token streams shall equal SbeTool-generated IR for every SbeTool-accepted pinned fixture, except for documented semantics-preserving normalizations. | IR model and XML-to-IR generator; 70 accepted upstream fixtures | all token fields, offsets, lengths, versions, component counts, values, metadata, normalization audit |
| SBE-IR-002 | Java IR as an equivalent input | `decode_ir` shall decode valid Java `.sbeir` input into the same `IrSchema` as equivalent XML and shall reject unknown versions, truncation, malformed lengths, and invalid token streams without out-of-bounds access. | Bootstrap IR decoder; bytes and file inputs | nominal equivalence, empty optionals, unknown version, truncation, malformed frame/token, trailing data policy |
| SBE-CG-001 | One authoritative generation path | All production codec generation shall consume validated `IrSchema`; equivalent XML and Java `.sbeir` inputs shall generate byte-identical deterministic Python source. | IR traversal and code generator; XML and `.sbeir` inputs | token validation, input equivalence, deterministic ordering, syntax/import, naming collision, migration |
| SBE-WIRE-001 | Java-to-Python interoperability | Python codecs shall decode SbeTool-generated payloads correctly for every covered row of the maintained wire matrix. | Generated decoders and runtime; Linux/Java 17 reference, Python 3.11-3.13 generated-source smoke | nominal values, boundaries, nulls, versions, malformed/truncated input, cursor order |
| SBE-WIRE-002 | Python-to-Java interoperability | Generated Java codecs shall decode Python-produced payloads correctly for every covered row of the maintained wire matrix; byte equality shall be required where SBE defines one canonical payload. | Generated encoders and runtime; Linux/Java 17 reference | nominal values, boundaries, overflow rejection before mutation, canonical bytes, partial-buffer failure |
| SBE-WIRE-003 | Header and version safety | Header-aware decoding shall reject wrong template IDs, wrong schema IDs, and short headers; absent versioned fields, groups, and variable data shall return their defined not-present result without reading bytes or advancing the cursor. | Generated message/group/var-data codecs | valid/headerless path, mismatch, truncation, every field kind before/at/after sinceVersion, cursor preservation |
| SBE-PY-001 | Python buffer and zero-copy contract | Generated codecs shall accept the documented read-only and writable buffer-protocol surfaces, preserve zero-copy fixed-array and raw variable-data access, and reject incompatible, non-contiguous, read-only, or undersized encode targets clearly. | Runtime buffer layer and generated wrappers; `bytes`, `bytearray`, `memoryview`, NumPy, `mmap` where applicable | read/write surfaces, contiguity, readonly, bounds, lifetime/sharing, endian views |
| SBE-PY-002 | Idiomatic typed API without wire loss | Generated APIs shall follow section 8.5 for Python naming, `IntEnum`, `IntFlag`, strict schema-directed text, iterators, exceptions, type hints, docstrings, raw wire access, and fluent setters without hiding unknown or null wire values. | Code generator and generated public API; Python 3.11-3.13 | known/unknown/null enum, flag combinations, ASCII/UTF-8 valid and invalid text, name collisions, typing/import |
| SBE-PY-003 | Pre-1.0 migration compatibility | When canonical Python names differ from currently documented generated names, compatible aliases or explicit release-note migrations shall preserve unambiguous behavior; ambiguous aliases shall fail generation rather than shadow another API. | Naming/codegen and release documentation | alias identity, collisions across canonical/alias/runtime/property names, deprecation, removal policy |
| SBE-PERF-001 | Maintained performance envelope | On the designated benchmark environment, live CI measurements shall remain within the approved per-scenario regression threshold and shall retain the zero-copy and wrapper-reuse invariants named by the benchmark contract. | Benchmark harness and performance CI; designated Linux/Python version | warmup, setup separation, every scenario, allocation/copy checks, noisy-run disposition, baseline promotion |
| SBE-DIST-001 | Installable and supportable distribution | Wheel and sdist artifacts shall contain the required license and compatibility documentation, install cleanly, expose the declared public API, and generate/import a working codec on every supported Python version. | Packaging, documentation, release CI; Python 3.11-3.13 | wheel/sdist contents, clean install, CLI/API smoke, license/notice, version metadata, unsupported-scope disclosure |

### 5.2 Baseline traceability ledger

This ledger records the observed starting point. Implementation links identify the
current allocation, not a promise to preserve that file layout. Target verification
names are maintained destinations to be created or expanded by the assigned phase.

| ID | Design and current implementation allocation | Implementation | Current maintained evidence | Evidence | Delivery phase and target verification |
| --- | --- | --- | --- | --- | --- |
| SBE-REF-001 | Reference manifest, fixture hashes, metadata/differential scripts, and Java 17 CI | implemented | Failure self-tests and a local 83-fixture diagnostic pass; retained Java 17 CI result pending | partial | Phase 0; `scripts/check_sbetool_compat.py`, manifest/hash checks, CI artifact |
| SBE-XML-001 | `parser/xml_parser.py`, `parser/validation.py` | partial | Maintained shrink-only 83-fixture differential; 27 decisions still differ | partial | Phases 1-2; `scripts/check_sbetool_compat.py` and focused parser tests |
| SBE-XML-002 | No resolver; direct `ElementTree.parse` | planned | None | missing | Phase 1; `tests/compat/test_sbetool_xinclude.py` plus resolver failure tests |
| SBE-XML-003 | `ValidationOptions`, parser flags | partial | Warning policy and strict-name unit tests cover a subset | partial | Phase 2; validation-mode matrix rows |
| SBE-IR-001 | `ir/model.py`, `ir/generator.py` | partial | Two structural unit tests; no Java token comparison | partial | Phase 3; `tests/compat/test_sbetool_ir.py` |
| SBE-IR-002 | No `.sbeir` decoder | planned | None | missing | Phase 3; `tests/unit/test_ir_decoder.py`, XML/IR equivalence differential |
| SBE-CG-001 | `codegen/emitter.py` consumes `SchemaDef` directly | planned | Generated codec tests cover XML path only | partial | Phase 4; source-identity and corpus generation/import tests |
| SBE-WIRE-001 | Generated decoders and `interop/java.py` | partial | One fixed-field Java-to-Python integration schema | partial | Phase 6; `tests/integration/test_java_wire_matrix.py` |
| SBE-WIRE-002 | Generated encoders and `interop/java.py` | partial | One fixed-field Python-to-Java integration schema | partial | Phase 6; same bidirectional wire matrix |
| SBE-WIRE-003 | Version guards exist; header identity checks do not | partial | Group/var-data version unit tests; no mismatch test | partial | Phase 5; header and all-field version matrix rows |
| SBE-PY-001 | `runtime/buffer.py`, primitives/var-data, generated wrappers | partial | Bytearray and NumPy zero-copy unit tests; broader buffer surfaces absent | partial | Phase 5; `tests/integration/test_buffer_matrix.py` |
| SBE-PY-002 | Method API and optional property facade; plain constant classes | partial | Generated-code smoke/property/reuse tests; strict text, enum/flag, docs/typing gaps | partial | Phase 5; `tests/integration/test_generated_api_contract.py` |
| SBE-PY-003 | Sanitization and collision checks | partial | Collision tests cover a narrow current-name surface | partial | Phase 5; canonical/alias/property collision matrix |
| SBE-PERF-001 | Benchmark harness and regression script | partial | Committed baseline/current report; workflow does not run a live benchmark | partial | Phase 7; performance CI result tied to revision/environment |
| SBE-DIST-001 | Hatch build, build/release workflows | partial | CI build/twine check; no clean install smoke and no repository license files | partial | Phase 7; wheel/sdist install matrix and artifact inspection |

### 5.3 Traceability maintenance rules

- Phase 0 shall promote the contracts into `docs/SBETOOL_COMPATIBILITY.md`, move
  lifecycle mappings into `tests/compat/traceability.toml`, and move configuration
  coverage into `tests/compat/matrix.toml` without changing IDs or weakening the
  contracts above.
- Every behavior-changing pull request shall list affected `SBE-*` IDs, closure
  obligations exercised, evidence added, remaining gaps, and gate impact.
- `partial` rows shall name the residual behavior or surface; they may not be
  promoted because an issue closed or a test with a similar name passed.
- A `verified` row shall link a reproducible result for the delivered revision,
  environment, configuration row, and complete obligation set.
- New promoted support claims require a requirement row and gate assignment before
  documentation advertises them.
- Reference, requirement, design, implementation, test, result, gate, and support
  documentation changes shall receive change-impact review together.

The maintained relationship is:

```mermaid
flowchart LR
    Need["Java parity or Python API need"]
    Req["Stable SBE-* requirement"]
    Design["Design allocation"]
    Impl["Implementation"]
    Proc["Verification procedure<br/>and matrix row"]
    Result["Revision-scoped result"]
    Gate["Capability gate"]
    Claim["Published support claim"]

    Need --> Req
    Req --> Design
    Design --> Impl
    Impl --> Proc
    Proc --> Result
    Result --> Gate
    Gate --> Claim
    Claim -->|change impact| Req
```

## 6. Baseline Architecture and Gaps (Historical)

This section records the architecture and gaps observed when the plan was approved.
It is not a current status report; see `docs/SBETOOL_COMPATIBILITY.md` and the
machine-readable traceability ledgers for maintained status.

The baseline generation path bypassed IR:

```text
XML -> SchemaDef -> emitter -> generated Python
          |
          +-> partial IR used only by tests and a summary CLI
```

Important gaps are:

- standard variable-data composites with `varData length="0"` are rejected;
- enum and set `encodingType` aliases are not resolved;
- character-valued enums and the `validValue value="..."` form are rejected;
- XInclude is not expanded;
- offsets, `valueRef`, `deprecated`, descriptions, semantic metadata, character
  encoding, epoch, time unit, and namespace metadata are incomplete or absent;
- composite and field offset validation is incomplete;
- IR declares `VALID_VALUE` and `CHOICE` signals but does not emit them;
- token versions, offsets, encoded lengths, component counts, constants, nulls,
  limits, and metadata do not yet match Java IR;
- code generation consumes `SchemaDef`, not `IrSchema`;
- Java `.sbeir` decoding is absent;
- message decoders do not validate template and schema IDs;
- ASCII setters silently ignore non-ASCII characters and truncate oversized values;
- the Java interop test covers one fixed-field-only schema;
- benchmark regression checks exist but are not run in CI;
- release metadata declares Apache-2.0 without repository `LICENSE` and `NOTICE`
  files.

## 7. Proposed Architecture

The target architecture has one authoritative internal representation and two input
front ends. Java owns the compatibility oracle; Python owns its generated API and
runtime.

```mermaid
flowchart LR
    Xml["SBE XML file"]
    Xi["Local XInclude resolver"]
    Parser["Python XML parser<br/>and semantic validator"]
    JavaIr["Java .sbeir file"]
    IrDecoder["Python .sbeir decoder"]
    Ir["Canonical IrSchema"]
    Codegen["IR-driven Python code generator"]
    Source["Deterministic generated module"]
    Runtime["Python flyweight runtime<br/>buffer + memoryview + NumPy"]
    Java["Pinned SbeTool 1.39.0"]
    Compare["Compatibility harness<br/>acceptance + IR + wire"]

    Xml --> Xi
    Xi --> Parser
    Parser --> Ir
    JavaIr --> IrDecoder
    IrDecoder --> Ir
    Ir --> Codegen
    Codegen --> Source
    Source --> Runtime
    Java -->|reference decisions and artifacts| Compare
    Parser -->|Python decisions and IR| Compare
    Runtime -->|Python payloads and decoded values| Compare
```

Implications:

- `IrSchema` is the only input accepted by the emitter.
- XML-derived and `.sbeir`-derived IR must compare equal after documented
  normalization.
- Schema parsing remains public for tooling, but generated-code behavior cannot
  depend on parser-only objects.
- The runtime remains independent of XML and Java tooling.
- The compatibility harness is test infrastructure, not a runtime package
  dependency.

## 8. Component Design

### 8.1 XML schema front end

Likely areas:

- `src/pysbe/parser/xml_parser.py`
- `src/pysbe/parser/validation.py`
- new `src/pysbe/parser/model.py`
- new `src/pysbe/parser/xinclude.py`

Changes:

- Move schema dataclasses into a dedicated model module.
- Retain all SBE metadata required to construct Java-equivalent IR:
  descriptions, package/namespace, semantic version, semantic type, character
  encoding, epoch, time unit, presence, versions, deprecation, offset, length,
  min/max/null/constant values, and `valueRef`.
- Treat `length="0"` as valid only where SBE permits a variable-data payload member.
- Resolve enum and set encoding types through named encoded types, including their
  primitive type, width, limits, presence, and null value.
- Parse integer, floating-point, NaN, infinity, and character literals according to
  the resolved primitive type.
- Support both element text and `value` attributes for enum valid values.
- Preserve multiple `<types>` sections and their optional package attributes.
- Expand local relative XIncludes by default for file-based parsing.
- Restrict includes to local files, detect cycles, and produce deterministic errors.
  Network includes, XPointer, and fallback processing remain unsupported unless a
  later reference fixture requires them.
- Reject unknown children in composites rather than silently ignoring layout-affecting
  nodes.

### 8.2 Semantic validation

Validation will be implemented as explicit passes over the resolved schema:

1. schema and message identity validation;
2. name and duplicate validation;
3. type resolution and cyclic-reference validation;
4. message header validation;
5. composite offset and encoded-length validation;
6. group dimension validation;
7. variable-data encoding validation;
8. enum/set encoding and value-range validation;
9. `valueRef`, presence, null, and constant validation;
10. version and deprecation validation;
11. field/group/data order, block length, and duplicate validation.

Each pass must have focused negative tests plus coverage through the upstream
acceptance differential. Warnings and errors will carry a stable path such as
`message.Car.fuelFigures.speed`.

### 8.3 Canonical IR

Likely areas:

- `src/pysbe/ir/model.py`
- `src/pysbe/ir/generator.py`
- new `src/pysbe/ir/decoder.py`
- new `src/pysbe/ir/signature.py`

`Encoding` and `IrToken` will cover the Java IR fields needed for complete comparison:

- signal, name, referenced name, field ID, version, deprecation;
- offset, encoded length, component token count;
- presence, primitive type, byte order;
- min, max, null, and constant values with representation metadata;
- character encoding, epoch, time unit, semantic type;
- description and package name.

`IrSchema` will include:

- schema ID and version;
- package and namespace;
- semantic version and byte order;
- header token stream;
- messages by template ID;
- captured named types.

The generator will emit complete enum valid-value and set-choice tokens, exact
begin/end component counts, field versions, offsets, encoded lengths, and
reference-compatible byte-order metadata.

The `.sbeir` decoder will be a small bootstrap decoder over the standardized SBE IR
schema. It must:

- validate the IR frame version;
- bounds-check every frame and token;
- reject malformed lengths and truncated input;
- preserve optional namespace and semantic-version values;
- produce the same `IrSchema` used by XML generation.

The project will not initially serialize `IrSchema` back to `.sbeir`.

### 8.4 IR-driven code generation

Likely areas:

- `src/pysbe/codegen/emitter.py`
- `src/pysbe/codegen/generate.py`
- `src/pysbe/ir/traversal.py`
- new typed codegen view helpers as needed

Changes:

- Change the emitter entry point from `SchemaDef` to `IrSchema`.
- Add typed traversal helpers that extract messages, fields, composites, enums,
  sets, groups, and variable-data layouts from balanced token streams.
- Validate token balance and component counts before emitting source.
- Generate identical Python source for equivalent XML-derived and
  Java-IR-derived schemas.
- Keep source ordering deterministic by schema order and stable type dependency
  order.
- Remove the unused template scaffold once the IR emitter owns all generation.
- Add generated-source syntax checks and import smoke tests for every accepted
  fixture that is within the supported code-generation surface.

### 8.5 Idiomatic generated Python API

The canonical method API remains explicit and allocation-conscious:

```python
encoder = CarEncoder.wrap_and_apply_header(buffer)
encoder.serial_number_set(123)
engine = encoder.engine()
fuel_figures = encoder.fuel_figures_begin(2)

decoder = CarDecoder.wrap(buffer)
serial_number = decoder.serial_number()
raw_model = decoder.model_raw()
model = decoder.model()
```

API rules:

- Generated classes use `PascalCase`; fields, methods, and properties use
  `snake_case`; enum and set members use `UPPER_SNAKE_CASE`.
- During the pre-1.0 migration, retain aliases for the current sanitized schema-case
  methods when they differ from the Python name. Detect collisions across canonical
  names, compatibility aliases, runtime methods, and property names before emitting
  source.
- Original schema names remain available as metadata so diagnostics and tooling can
  map Python names back to XML exactly.
- Message, composite, and group wrapper classes expose schema constants and
  docstrings.
- Scalar setters return `self`, enabling optional fluent use without requiring it.
- Generated enums subclass `IntEnum`; generated sets subclass `IntFlag`.
- Enum fields provide a raw integer accessor. The typed accessor follows SBE null
  and unknown-value behavior without losing access to the wire value.
- Sets provide typed flags and a raw integer accessor.
- Fixed arrays expose zero-copy NumPy views. Setters accept Python sequences,
  buffer-protocol values, and NumPy arrays with exact length checks.
- Fixed character fields expose raw views plus explicit `_as_str()` and `_set_str()`
  helpers.
- Variable data returns `memoryview` by default. `_as_str()` is emitted only when a
  character encoding is declared.
- Text writes use strict encoding and reject values exceeding the schema limit.
- Repeating groups remain stateful iterators that reuse one entry wrapper. Generated
  documentation warns callers not to retain entries as independent objects.
- Group and variable-data operations enforce schema order through the shared cursor.
- The lazy `fields` facade remains limited to scalar fixed fields and delegates to
  the canonical methods.

### 8.6 Runtime correctness

Likely areas:

- `src/pysbe/runtime/buffer.py`
- `src/pysbe/runtime/primitives.py`
- `src/pysbe/runtime/vardata.py`
- `src/pysbe/runtime/flyweight.py`
- `src/pysbe/runtime/errors.py`

Changes:

- Validate message template and schema IDs when applying a header.
- Keep an explicit headerless wrap path for callers that already validated routing.
- Use stable exceptions for header mismatch, invalid enum value, text encoding,
  cursor order, invalid group count, and buffer bounds.
- Enforce signed and unsigned group-count limits before writing dimensions.
- Enforce variable-data maximum length before mutating the destination buffer.
- Preserve the cursor when a group or variable-data field is absent at the acting
  version.
- Add length, skip, encoded-length, and decoded-length helpers where they clarify
  cursor-safe traversal.
- Keep strict bounds checks enabled by default. The existing environment-controlled
  fast mode remains opt-in and receives separate tests.

### 8.7 Public API and CLI

Target public entry points:

```python
parse_schema_file(path, *, xinclude=True, validate=True, ...) -> SchemaDef
generate_ir_file(path, *, xinclude=True, validate=True, ...) -> IrSchema
decode_ir(path_or_buffer) -> IrSchema
generate_from_ir(ir_or_path, output_dir, *, module_name=None, ...) -> GeneratedArtifact
generate(schema_path, output_dir, *, module_name=None, ...) -> GeneratedArtifact
ir_summary(ir) -> dict[str, object]
```

Migration:

- Keep `parse_schema` as an alias for `parse_schema_file` during the pre-1.0
  transition.
- Change `generate_ir_file` to return `IrSchema`; move its current summary behavior
  to `ir_summary`.
- Keep `pysbe generate-ir` as a human-readable JSON inspection command, but emit the
  full token representation or an explicitly labeled summary.
- Allow `pysbe generate` to accept XML or `.sbeir`, selected by suffix or an explicit
  input-format option.
- Add `pysbe check-compat` as a developer command only if it remains a thin wrapper
  around the maintained compatibility script.

## 9. Java Reference and CI Design

### 9.1 Compatibility harness

Add `scripts/check_sbetool_compat.py` and supporting test utilities that:

1. verify the SbeTool version, commit metadata, JAR checksum, and vendored resources;
2. run Python and Java acceptance checks for every pinned XML fixture;
3. decode Java-produced `.sbeir` files in Python;
4. compare schema metadata and complete token signatures;
5. run the relative-XInclude case with XInclude enabled in both implementations;
6. report the first structural difference with a stable token path;
7. exit nonzero for any unapproved mismatch.

During incremental implementation, a checked-in mismatch ledger may temporarily
enumerate known failures. CI must enforce that:

- no new mismatch appears;
- resolved mismatches are removed from the ledger in the same change;
- the ledger reaches zero before parity is declared.

The final gate has no acceptance or IR mismatch allowlist.

### 9.2 IR normalization

Only representation differences that do not affect schema or wire behavior may be
normalized. Initial expected candidates are:

- default `char` character encoding represented as omitted versus `US-ASCII`;
- occurrence-dependent outer offsets in captured type dictionaries.

Message-token offsets must not be normalized. Every normalization must be documented
in the compatibility ledger and covered by a focused test.

### 9.3 Maintained configuration and interoperability matrix

The matrix below is the historical initial coverage plan. Phase 0 moved it to a
machine-checkable manifest without changing matrix IDs or requirement mappings.
Status means:

- `Gap`: no maintained integration or differential evidence covers the row;
- `Partial`: maintained evidence covers only named permutations or surfaces;
- `Covered`: every listed permutation and negative obligation has revision-scoped
  maintained evidence.

| Matrix ID | Area and behavior-changing axes | Required representative permutations | Requirement IDs | Target verification | Baseline status and exact gap |
| --- | --- | --- | --- | --- | --- |
| CFG-REF-01 | Java reference version, artifact, fixtures | correct 1.39.0 pin; missing JAR; wrong digest; changed fixture; deliberate reference upgrade | SBE-REF-001 | compatibility harness self-tests and fixture synchronization | Partial — enforcement is implemented; retained Java 17 CI evidence is pending |
| CFG-XML-01 | Default XML acceptance | all 83 pinned upstream files in SbeTool default mode, including every accepted and rejected decision | SBE-XML-001 | `scripts/check_sbetool_compat.py` | Partial — maintained differential passes with 27 open nonconformances |
| CFG-XML-02 | File composition | XInclude on/off; relative include; nested relative path; cycle; missing file; network/unsupported form | SBE-XML-002 | `test_sbetool_xinclude.py` and focused resolver tests | Gap — no resolver |
| CFG-XML-03 | Validation controls | default; `validate=False`; warnings emitted; warnings suppressed; warnings fatal; fatal plus suppressed | SBE-XML-003 | parser API/CLI parameterized tests | Partial — warning and strict-name subsets only |
| CFG-IR-01 | XML-derived Java IR parity | all 70 accepted upstream fixtures; metadata and every token field; each approved normalization disabled/enabled | SBE-IR-001 | `test_sbetool_ir.py` | Gap — no Java IR differential |
| CFG-IR-02 | Input format and IR failure behavior | equivalent XML and `.sbeir`; bytes and file input; unknown version; truncation at frame/token/var-data; malformed length | SBE-IR-002, SBE-CG-001 | IR decoder unit tests and source-identity differential | Gap — `.sbeir` unsupported |
| CFG-WIRE-01 | Primitive and byte-order wire behavior | all signed/unsigned widths, `char`, float, double; min/typical/max/null; little and big endian; Java→Python and Python→Java | SBE-WIRE-001, SBE-WIRE-002 | primitive wire schema set in `test_java_wire_matrix.py` | Partial — one little-endian fixed-field schema |
| CFG-WIRE-02 | Presence and fixed layout | required, optional, constant, `valueRef`; fixed numeric array, blob, text; enum, set, referenced/nested composite; explicit offset and block-length extension | SBE-WIRE-001, SBE-WIRE-002, SBE-PY-002 | layout/type wire schema set | Partial — a few local generated-code tests, no broad Java evidence |
| CFG-WIRE-03 | Repeating groups | count 0/1/many; nesting depth 1/2; fixed-only and group-with-var-data; encoder exhaustion; decoder truncation; both directions | SBE-WIRE-001, SBE-WIRE-002, SBE-WIRE-003 | group wire schema set | Partial — local round trip only |
| CFG-WIRE-04 | Variable data and text | raw bytes, US-ASCII, UTF-8; length 0/typical/maximum/overflow; valid/invalid text; group member/top-level; both directions | SBE-WIRE-001, SBE-WIRE-002, SBE-PY-002 | var-data wire schema set | Partial — UTF-8-like local round trip, no strict encoding or Java matrix |
| CFG-WIRE-05 | Version and header safety | each fixed/array/composite/enum/set/group/var-data field before/at/after `sinceVersion`; valid/wrong template/wrong schema/short/headerless; cursor unchanged when absent | SBE-WIRE-003 | version/header schema set and malformed payload tests | Partial — group/var-data absence covered locally; header mismatch accepted |
| CFG-BUF-01 | Buffer surfaces | decode from `bytes`, `bytearray`, read-only/writable `memoryview`, NumPy, and `mmap`; encode to writable contiguous surfaces; read-only/non-contiguous/undersized failures | SBE-PY-001 | `test_buffer_matrix.py` | Partial — bytearray and NumPy sharing only |
| CFG-API-01 | Generated Python API | canonical/alias/property naming; collision cases; `IntEnum` known/null/unknown; `IntFlag` combinations; raw access; docstrings/type hints; fluent setters | SBE-PY-002, SBE-PY-003 | `test_generated_api_contract.py`, static type/import smoke | Partial — current method/property/reuse subset |
| CFG-RUN-01 | Runtime safety mode | bounds checks on/off across scalar, array, group, and var-data nominal accesses; strict-mode negative bounds/truncation; same valid payload results | SBE-PY-001, SBE-WIRE-003 | parameterized runtime and generated-code tests | Partial — runtime helpers covered narrowly, generated modes are not a matrix |
| CFG-PY-01 | Supported Python versions | 3.11, 3.12, 3.13 generate/import/run representative fixed, group, var-data, versioned, big-endian, and `.sbeir` schemas | SBE-CG-001, SBE-PY-002, SBE-DIST-001 | generated-source CI matrix | Partial — unit suite runs on all versions; Java and artifact smoke use one |
| CFG-PERF-01 | Performance environment and scenarios | designated Python/Linux runner; encode, decode, round trip, group-heavy, var-data-heavy, branch/version-heavy; bounds mode disposition; zero-copy/reuse assertions | SBE-PERF-001 | live benchmark CI artifact | Partial — harness exists, no live CI job |
| CFG-DIST-01 | Distribution form | wheel and sdist on clean Python 3.11-3.13 environments; API/CLI import; XML and `.sbeir` generation; license/notice and compatibility docs present | SBE-DIST-001 | artifact install matrix | Partial — build/twine check only |

Coverage selection follows these rules:

1. The pinned XML acceptance and IR rows are exhaustive, not sampled.
2. Each primitive width, byte order, presence mode, field kind, version boundary,
   input format, wire direction, and supported buffer surface appears in at least
   one maintained integration row.
3. Interactions with distinct failure modes receive targeted combinations rather
   than relying only on pairwise coverage: version × field kind, text encoding ×
   length, group depth × var-data, header state × wrap mode, and buffer mutability ×
   encode/decode.
4. Remaining cross-products use a documented pairwise set to control runtime. The
   matrix manifest records exactly which row covers each axis value and interaction.
5. A row becomes `Covered` only when its positive, boundary, and named negative cases
   pass in the claimed environment. A broad passing test does not cover an unlisted
   permutation by implication.

For every applicable wire permutation:

- Java encodes and Python decodes with value and cursor assertions;
- Python encodes and a generated Java decoder validates values;
- byte equality is asserted where both encoders are expected to produce the same
  canonical payload.

### 9.4 CI jobs

The intended CI structure is:

1. **Quality matrix:** Python 3.11–3.13, Ruff, mypy, unit tests.
2. **Java compatibility:** Linux, Java 17, pinned SbeTool JAR, fixture synchronization,
   acceptance differential, IR differential, XInclude, and wire matrix.
3. **Generated-source matrix:** generate and import representative schemas on all
   supported Python versions.
4. **Performance:** stable runner, benchmark current code, compare with the maintained
   baseline, and retain results as artifacts.
5. **Distribution:** build wheel and sdist, run metadata checks, install each artifact
   in a clean environment, and run a generated-code smoke test.

Cache the verified Maven JAR and Java-generated fixture workspace by SbeTool version
and fixture hash. CI must never silently select the newest local or Maven artifact.
Compatibility, matrix, performance, and distribution jobs will publish structured
results containing the git revision, requirement IDs, matrix IDs, procedure version,
Python/Java/OS environment, result, and deviation disposition. Ledger promotion to
`verified` requires those retained results; a green job name alone is insufficient.

## 10. Implementation Phases

Each phase is intended to be independently reviewable. Correctness phases precede
performance tuning. Phase completion authorizes only the state transitions supported
by reviewed implementation and revision-scoped evidence; it does not automatically
mark every assigned requirement `implemented` or `verified`.

### Phase 0: Freeze the reference and make drift visible — complete

Requirements: `SBE-REF-001`; establishes maintained rows and work mappings for every
`SBE-*` requirement.

Delivery status: complete. The delivered CI workflow produces the retained Java 17
evidence required for release promotion.

Changes:

- Add the SbeTool reference manifest and vendored-resource hash manifest.
- Add the Java acceptance runner and a Python report mode.
- Move the requirement ledger and configuration matrix to checked-in
  machine-readable artifacts with validation for IDs, states, residual gaps, gate
  membership, and evidence metadata.
- Add a checked-in nonconformance ledger containing the 27 official-corpus
  mismatches, linked to `SBE-XML-001`.
- Add CI that rejects new mismatches while permitting only the enumerated baseline.
- Add a pull-request requirement-impact template.
- Document local Java prerequisites and exact commands.

Completion evidence:

- CI proves it is running SbeTool 1.39.0.
- All 83 pinned upstream fixture decisions are reported deterministically.
- Any added or changed mismatch fails CI.
- Ledger validation rejects duplicate IDs, invalid states, incomplete partial rows,
  unsupported gate closure, and evidence without revision/environment metadata.

### Phase 1: Complete the schema model and XML front end — complete

Requirements: `SBE-XML-002`; implementation progress on `SBE-XML-001`,
`SBE-XML-003`, and `SBE-IR-001`.

Changes:

- Split parser model, XInclude, and validation responsibilities.
- Preserve the complete metadata required by IR.
- Implement local relative XInclude with cycle detection.
- Support variable-data `length="0"`.
- Resolve enum/set encoding aliases.
- Parse character enum values and `validValue value="..."`.
- Parse explicit offsets, `valueRef`, versions, deprecation, descriptions, semantic
  metadata, and character encodings.

Completion evidence:

- Every SbeTool-accepted upstream fixture parses successfully in Python.
- The XInclude fixture resolves to the expected types and messages.
- No schema is rejected because of an unsupported literal or encoding alias.
- Focused parser tests cover every new construct.

### Phase 2: Match SbeTool semantic validation — complete

Requirements: `SBE-XML-001`, `SBE-XML-003`.

Changes:

- Implement the ordered validation passes in section 8.2.
- Match default acceptance and warning/error classification.
- Reject the invalid composite-offset fixture currently accepted by Python.
- Add stable path-rich diagnostics.

Completion evidence:

- Python and SbeTool agree on all 83 upstream accept/reject decisions.
- The acceptance mismatch ledger is empty.
- `validate=False`, warning suppression, and fatal-warning behavior have focused tests.

### Phase 3: Complete canonical IR and Java `.sbeir` decoding — complete

Requirements: `SBE-IR-001`, `SBE-IR-002`.

Changes:

- Expand the IR model with complete token and encoding metadata.
- Generate reference-compatible tokens from the resolved schema.
- Implement the bootstrap `.sbeir` decoder.
- Add structural signature and first-difference reporting.
- Replace summary-only IR tests with exact token assertions.

Completion evidence:

- Normalized metadata and token signatures match SbeTool for all 70 accepted upstream
  schemas.
- The relative-XInclude IR matches.
- XML-derived and Java-IR-derived `IrSchema` values compare equal for maintained
  fixtures.
- Malformed and truncated `.sbeir` inputs fail safely.

### Phase 4: Route all code generation through IR — complete

Requirement: `SBE-CG-001`.

Changes:

- Introduce token traversal and validated codegen views.
- Convert the emitter to accept only `IrSchema`.
- Implement `generate_from_ir`.
- Make XML generation parse XML, generate IR, and call the same IR emitter.
- Remove parser-model dependencies from codegen.
- Remove unused placeholder template and enum runtime scaffolding.

Completion evidence:

- Equivalent XML and `.sbeir` inputs generate byte-identical Python source.
- Existing generated-code tests pass through the IR path.
- Accepted corpus schemas within the codec surface generate syntactically valid,
  importable modules.
- No production codegen call bypasses IR.

### Phase 5: Harden and Pythonize the generated API — complete

Requirements: `SBE-WIRE-003`, `SBE-PY-001`, `SBE-PY-002`, `SBE-PY-003`.

Changes:

- Add strict header identity validation and explicit headerless wrapping.
- Generate `IntEnum` and `IntFlag` types plus raw accessors.
- Enforce exact array lengths and strict character encodings.
- Add fluent setter returns, schema metadata, type hints, and docstrings.
- Complete version behavior for all field kinds.
- Add cursor-safe group/var-data length and skip helpers.
- Retain wrapper reuse and make the lazy property facade available by default.

Completion evidence:

- Generated API tests cover all rules in section 8.5.
- Wrong headers and invalid text fail with stable exceptions.
- Version-absent group and var-data access does not advance the cursor.
- Zero-copy NumPy and `memoryview` assertions remain true.
- Existing documented APIs either remain valid or have documented migration aliases.

### Phase 6: Expand Java wire interoperability — complete

Requirements: `SBE-WIRE-001`, `SBE-WIRE-002`; closes remaining matrix obligations
for `SBE-WIRE-003`.

Changes:

- Replace the fixed-field-only Java helper with schema-specific or reusable fixture
  drivers capable of groups, variable data, enums, sets, arrays, and versions.
- Implement every wire row in section 9.3.
- Store only deterministic schemas and necessary golden binaries.
- Add Java-to-Python, Python-to-Java, and canonical byte-equality assertions.

Completion evidence:

- Every required matrix row has bidirectional Java evidence.
- Baseline, extension, keyword/reserved-name, nested-group, and versioned fixtures pass
  in CI.
- The compatibility ledger states the exact wire cases verified.

### Phase 7: Performance, robustness, and release readiness — complete

Requirements: `SBE-PERF-001`, `SBE-DIST-001`; reconciles every other row, gate, and
published support claim before release.

Changes:

- Profile the completed IR-driven generator and runtime before optimizing.
- Restore or improve benchmark throughput without weakening default validation.
- Add allocation/copy assertions for fixed arrays, raw variable data, and wrapper
  reuse.
- Add property-based tests for primitive boundaries, arrays, lengths, and malformed
  buffers.
- Fuzz XML and `.sbeir` parsing with bounded corpus tests where practical.
- Run benchmark regression checks in CI.
- Replace this implementation plan with maintained architecture, compatibility, and
  contribution documentation once the work is complete.
- Add `LICENSE`, `NOTICE`, release notes, version policy, and clean artifact-install
  tests.

Completion evidence:

- No maintained benchmark exceeds the approved regression threshold.
- Bounds-on and bounds-reduced modes both pass their defined suites.
- Wheel and sdist install and generate a working codec in clean environments.
- All compatibility gates are green with no mismatch allowlist.
- Documentation makes no claim broader than the maintained evidence.

## 11. Phase Dependencies

```mermaid
flowchart LR
    P0["Phase 0<br/>Reference harness"]
    P1["Phase 1<br/>XML front end"]
    P2["Phase 2<br/>Validation parity"]
    P3["Phase 3<br/>Canonical IR"]
    P4["Phase 4<br/>IR-driven codegen"]
    P5["Phase 5<br/>Python API hardening"]
    P6["Phase 6<br/>Wire matrix"]
    P7["Phase 7<br/>Performance and release"]

    P0 --> P1
    P1 --> P2
    P1 --> P3
    P2 --> P3
    P3 --> P4
    P4 --> P5
    P5 --> P6
    P6 --> P7
```

During delivery, Phase 0 remained active throughout the project: its allowlist shrank
as Phases 1–3 landed. Focused wire tests accompanied the phases, and Phase 6 closed
the maintained wire matrix.

## 12. Capability Gates

A gate is a durable support boundary, not a phase synonym. A gate is complete only
when every assigned requirement is `implemented / verified`, the gate-level
evidence below passes for the delivered revision and claimed environment, and no
blocking deviation remains.

| Gate | Capability claim unlocked | Assigned requirement IDs | Gate-level acceptance evidence | Baseline state |
| --- | --- | --- | --- | --- |
| G-REF | The Java oracle and fixture corpus are reproducible | SBE-REF-001 | correct pin succeeds; wrong JAR digest and changed fixture fail; upgrade procedure demonstrated | Open — partial implementation/evidence |
| G-XML | Default XML schema acceptance matches SbeTool | SBE-XML-001, SBE-XML-003 | 83/83 decisions match with no allowlist; validation-mode contract passes | Open — partial implementation/evidence |
| G-XI | Maintained local relative XInclude is supported | SBE-XML-002 | Java/Python included-schema and IR equality plus every named include failure | Open — planned/missing |
| G-IR | XML-derived IR matches SbeTool | SBE-IR-001 | complete normalized equality for all 70 accepted upstream fixtures; normalization audit passes | Open — partial implementation/evidence |
| G-SBEIR | Java `.sbeir` is a safe equivalent input | SBE-IR-002 | XML/IR equality and malformed-input matrix pass | Open — planned/missing |
| G-CODEGEN | Codec generation has one deterministic IR path | SBE-CG-001 | XML and `.sbeir` produce byte-identical source; corpus generation/import evidence passes | Open — planned/partial evidence |
| G-WIRE | Maintained SBE wire surface is bidirectionally Java-compatible | SBE-WIRE-001, SBE-WIRE-002, SBE-WIRE-003 | every applicable `CFG-WIRE-*` row is Covered in both directions with canonical-byte cases | Open — partial implementation/evidence |
| G-PYAPI | Generated codecs provide the documented idiomatic Python contract | SBE-PY-001, SBE-PY-002, SBE-PY-003 | every `CFG-BUF-*`, `CFG-API-*`, and `CFG-RUN-*` row is Covered on Python 3.11-3.13 | Open — partial implementation/evidence |
| G-PERF | The maintained performance and zero-copy envelope is supported | SBE-PERF-001 | live revision-scoped `CFG-PERF-01` result passes and is retained | Open — partial implementation/evidence |
| G-DIST | A parity-capable release is installable and supportable | SBE-DIST-001 plus prerequisites G-REF through G-PERF | `CFG-DIST-01` passes; license, notice, compatibility ledger, and scope claims reconcile | Open — partial implementation/evidence |

Parity with the maintained Java reference may be published only after every gate is
complete. A narrower prerelease claim must name exactly which completed gates and
matrix rows support it.

## 13. Test Strategy

Every maintained verification procedure shall declare the `SBE-*` requirements and
`CFG-*` rows it covers. CI results shall record the delivered revision and relevant
environment. Parameterized cases may share setup, but each matrix permutation must
remain individually identifiable in failure output and evidence artifacts.

### 13.1 Unit tests

- primitive literal parsing and boundary values;
- metadata preservation;
- type alias and reference resolution;
- XInclude paths, cycles, and unsupported forms;
- every semantic validation pass;
- exact IR tokens and component counts;
- `.sbeir` frame/token decoding and malformed inputs;
- generated naming and collisions;
- strict text encoding and exact array lengths;
- header identity and bounds errors;
- cursor and version behavior;
- NumPy and `memoryview` sharing.

### 13.2 Differential tests

- Java/Python acceptance for all pinned schemas;
- Java/Python normalized IR signatures;
- XML-derived versus `.sbeir`-derived Python IR;
- generated-source identity across input formats.

### 13.3 Integration tests

- import generated modules;
- bidirectional Java payload tests;
- multi-message dispatch with correct and incorrect headers;
- extension/version decoding;
- nested group and var-data traversal;
- read-only and writable buffer variants;
- big-endian payloads.

### 13.4 Performance tests

- code generation and import setup;
- fixed-field encode and decode;
- round trip;
- group-heavy;
- variable-data-heavy;
- branch/version-heavy;
- retained wrapper reuse;
- allocation/copy counters outside and inside the documented hot-path boundary.

## 14. Risks and Mitigations

| Risk | Impact | Mitigation |
| --- | --- | --- |
| Parser and codegen diverge during migration | two inconsistent semantics | make IR the only emitter input in Phase 4; remove schema-model imports from codegen |
| Broad parser changes admit invalid schemas | false compatibility claims | use the Java acceptance differential from Phase 0 and shrink-only mismatch ledger |
| Complete IR work becomes one large change | difficult review and diagnosis | land metadata model, token generation, signature comparison, and `.sbeir` decoding as focused changes within Phase 3 |
| Python enum ergonomics harm forward compatibility | unknown future values become undecodable | retain raw integer access and test Java unknown/null behavior explicitly |
| Strict text handling breaks callers relying on truncation | behavior change | treat silent truncation as a correctness bug, document it, and provide explicit caller-side truncation examples |
| Wrapper reuse causes retained-object surprises | incorrect group/composite reads | document mutable flyweight lifetime and test rebind/rewind behavior |
| Java CI becomes slow or flaky | reduced developer feedback | pin and cache verified artifacts, separate quality and compatibility jobs, report first structural difference |
| Correctness work regresses throughput | adoption risk | benchmark every phase, optimize only after semantic gates pass, keep bounds reduction opt-in |
| Vendored fixtures drift from upstream | invalid differential evidence | verify byte hashes against the pinned checkout in CI |
| Compatibility scope expands without evidence | misleading release claims | maintain the compatibility ledger and require a gate for every promoted claim |
| Requirement or evidence mappings become stale | false gate closure or orphan work | validate ledgers in CI, require PR impact declarations, and reconcile code/tests/docs before each gate promotion |
| Configuration coverage grows combinatorially | slow, opaque CI that still misses boundaries | keep acceptance/IR exhaustive, use targeted interactions for distinct failures, and record a reviewable pairwise set for the remaining cross-product |

## 15. Maintained Deliverables

The completed effort should leave these durable artifacts:

- `docs/ARCHITECTURE.md` describing the XML/`.sbeir`/IR/codegen pipeline;
- `docs/SBETOOL_COMPATIBILITY.md` containing the canonical `SBE-*` contracts, pin,
  normalizations, gates, promoted claims, and unsupported scope;
- `tests/compat/traceability.toml` containing implementation/evidence state and
  bidirectional delivery mappings;
- `tests/compat/matrix.toml` containing maintained `CFG-*` permutations, procedures,
  claimed environments, and coverage status;
- `test/resources/UPSTREAM_SBETOOL.toml` and fixture hash manifest;
- `scripts/check_sbetool_compat.py`;
- complete parser, validator, IR, `.sbeir`, codegen, runtime, and interop tests;
- benchmark baseline and CI artifact reports;
- generated API and migration documentation;
- `LICENSE`, `NOTICE`, and release notes.

This plan is complete when it can be retired in favor of those maintained documents
and all completion gates remain enforced by CI.
