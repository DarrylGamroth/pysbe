# Benchmarks

Microbenchmark harness for generated `pysbe` codecs and runtime paths.

## Run

```bash
source .venv/bin/activate
python benchmarks/run_benchmarks.py
# Optional: include allocation counters (slower)
python benchmarks/run_benchmarks.py --measure-allocations
```

Writes `benchmarks/results/latest.json`.
The report includes `setup` timings (generation/import/initial encode) separate from timed scenarios.

## Regression Check

```bash
source .venv/bin/activate
python scripts/check_perf_regression.py \
  --baseline benchmarks/results/baseline.json \
  --current benchmarks/results/latest.json \
  --max-regression-factor 1.35
```

Exit codes:
- `0`: pass
- `1`: regression detected
- `2`: missing report/baseline

## CI Usage

Run both commands and fail on non-zero exit from `check_perf_regression.py`.
