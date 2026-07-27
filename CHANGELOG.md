# Changelog

## Unreleased

- Generate the lazy scalar `codec.fields` property facade by default where
  applicable, while keeping method accessors and fluent setters as the canonical
  SBE API.

## 0.2.0 — 2026-07-26

- Pin the compatibility authority to SbeTool 1.39.0 and its 83-schema corpus.
- Match all 83 default XML acceptance decisions and all 70 accepted IR streams.
- Add safe Java `.sbeir` decoding and a single IR-driven code-generation path.
- Add local relative XInclude, complete schema metadata, and validation controls.
- Add typed enums/flags, strict text and arrays, fluent setters, and header checks.
- Expand Java wire tests across primitives, byte order, versions, groups, sets,
  enums, arrays, variable data, and canonical byte equality.
- Add Python buffer-surface tests, live performance CI, and clean artifact installs.
- Add weekly Dependabot updates and full-suite Python coverage reporting to Codecov.
- Add schema-aware generated docstrings for IDEs, `help()`, and documentation tools.
- Attribute Rubus Technologies Inc. and the original Simple Binary Encoding project.
