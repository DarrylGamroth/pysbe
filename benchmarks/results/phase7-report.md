# Phase 7+ Performance Report

Generated at: 2026-03-03T06:54:30.484100+00:00
Python: 3.13.5
Platform: Linux-6.12.57+deb13-amd64-x86_64-with-glibc2.41
Schema: `benchmarks/schemas/phase7-benchmark.xml`

Setup (not included in scenario timing):
- generate: 1.631 ms
- import: 6.262 ms
- initial encode: 0.093 ms

| Scenario | ns/op | msg/s | elapsed ms |
|---|---:|---:|---:|
| decode_only | 9179.2 | 108,941.8 | 64.3 |
| encode_only | 12344.2 | 81,009.8 | 74.1 |
| round_trip | 21076.1 | 47,447.0 | 105.4 |
| group_heavy | 61060.8 | 16,377.1 | 122.1 |
| vardata_heavy | 20562.8 | 48,631.4 | 51.4 |
| branch_heavy | 32841.6 | 30,449.2 | 82.1 |

Regression guardrail:
- `python scripts/check_perf_regression.py --baseline benchmarks/results/baseline.json --current benchmarks/results/latest.json --max-regression-factor 1.35`
