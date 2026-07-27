# Architecture

`pysbe` has one semantic pipeline:

```mermaid
flowchart LR
    XML["SBE XML"] --> Parser["XML parser and validator"]
    Parser --> IR["Canonical IrSchema"]
    SBEIR["Java .sbeir"] --> Decoder["Bounds-checked IR decoder"]
    Decoder --> IR
    IR --> View["Validated codegen view"]
    View --> Emitter["Deterministic Python emitter"]
    Emitter --> Codec["Generated flyweight codecs"]
    Codec --> Buffer["Caller-owned buffer"]
```

The XML parser preserves SBE metadata and performs structural checks in all modes.
Default semantic validation matches SbeTool 1.39.0. `validate=False` disables the
optional semantic passes, but never disables XML well-formedness, required
attributes, type resolution, or memory-safety checks.

The canonical `IrSchema` is the boundary between schema interpretation and code
generation. The emitter has no parser-model dependency. XML and Java `.sbeir`
inputs that represent the same schema therefore produce byte-identical source.

Generated codecs are mutable flyweights. They retain a caller-owned buffer and
reuse nested composite and group wrappers. Keeping a nested wrapper across another
accessor call is unsafe because the same object can be rebound. Fixed primitive
arrays and raw variable data are zero-copy views.

Bounds checks are enabled by default. `PYSBE_BOUNDS_CHECKS=0` is an opt-in reduced
mode for trusted payloads; parsing, header identity, type, mutability, and
contiguity checks remain part of the public safety contract.
