from __future__ import annotations

import argparse
import gc
import json
import platform
import sys
import tempfile
import time
import tracemalloc
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from pysbe.generate import generate


def load_generated_module(schema_path: Path, module_name: str = "Perf"):
    with tempfile.TemporaryDirectory(prefix="pysbe-bench-") as tmp:
        tmp_dir = Path(tmp)
        gen_start = time.perf_counter_ns()
        artifact = generate(schema_path=schema_path, output_dir=tmp_dir, module_name=module_name)
        gen_end = time.perf_counter_ns()
        import_start = time.perf_counter_ns()
        spec = spec_from_file_location(module_name, artifact.output_path)
        if spec is None or spec.loader is None:
            raise RuntimeError("failed to import generated module")
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        import_end = time.perf_counter_ns()
        return module, {
            "generate_ms": (gen_end - gen_start) / 1_000_000.0,
            "import_ms": (import_end - import_start) / 1_000_000.0,
        }


def encode_message(
    module,
    buffer: bytearray,
    *,
    leg_count: int,
    tag_count: int,
    text_size: int,
) -> None:
    enc = module.TradeEncoder.wrap_and_apply_header(buffer, 0)
    enc.seqNum_set(123456789)
    enc.qty_set(77)
    enc.price_set(-12345)
    enc.levels_set([1, 2, 3, 4])

    legs = enc.legs_begin(leg_count)
    for i in range(leg_count):
        leg = legs.next()
        leg.px_set(1000 + i)
        tags = leg.tags_begin(tag_count)
        for j in range(tag_count):
            tag = tags.next()
            tag.code_set((i + 1) * 10 + j)
        leg.note_set(f"leg-{i:02d}".ljust(8, "x"))

    enc.text_set("x" * text_size)


def decode_message(module, payload: bytes | bytearray) -> int:
    dec = module.TradeDecoder.wrap(payload, 0)
    checksum = int(dec.seqNum()) + int(dec.qty()) + int(dec.price())
    levels = dec.levels()
    checksum += int(levels[0]) + int(levels[3])

    legs = dec.legs()
    for leg in legs:
        checksum += int(leg.px())
        tags = leg.tags()
        for tag in tags:
            checksum += int(tag.code())
        checksum += len(leg.note_as_str())

    checksum += len(dec.text_as_str())
    return checksum


@dataclass(frozen=True)
class Scenario:
    name: str
    iterations: int
    warmup: int


def run_scenario(fn, scenario: Scenario, *, measure_allocations: bool = False) -> dict[str, float]:
    for _ in range(scenario.warmup):
        fn()

    allocated_blocks_before = 0
    if measure_allocations:
        gc.collect()
        tracemalloc.start()
        allocated_blocks_before = sys.getallocatedblocks()

    checksum = 0
    start = time.perf_counter_ns()
    for _ in range(scenario.iterations):
        checksum ^= int(fn())
    end = time.perf_counter_ns()

    alloc_peak_bytes = 0
    alloc_block_delta = 0
    if measure_allocations:
        _, alloc_peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        alloc_block_delta = sys.getallocatedblocks() - allocated_blocks_before

    elapsed_ns = end - start
    ns_per_op = elapsed_ns / scenario.iterations
    msg_per_sec = 1_000_000_000.0 / ns_per_op
    result: dict[str, float] = {
        "iterations": float(scenario.iterations),
        "elapsed_ms": elapsed_ns / 1_000_000.0,
        "ns_per_op": ns_per_op,
        "msg_per_sec": msg_per_sec,
        "checksum": float(checksum),
    }
    if measure_allocations:
        result["alloc_peak_bytes"] = float(alloc_peak_bytes)
        result["alloc_block_delta"] = float(alloc_block_delta)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Run pysbe microbenchmarks")
    parser.add_argument(
        "--schema",
        default=str(Path("benchmarks/schemas/phase7-benchmark.xml")),
        help="SBE schema used for benchmark generation",
    )
    parser.add_argument(
        "--out",
        default=str(Path("benchmarks/results/latest.json")),
        help="Path to output JSON benchmark report",
    )
    parser.add_argument(
        "--measure-allocations",
        action="store_true",
        help="Collect allocation counters for each scenario (slower)",
    )
    args = parser.parse_args()

    schema_path = Path(args.schema)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    module, setup_timing = load_generated_module(schema_path)

    base_buffer = bytearray(8192)
    warmup_start = time.perf_counter_ns()
    encode_message(module, base_buffer, leg_count=2, tag_count=2, text_size=32)
    warmup_end = time.perf_counter_ns()

    branch_state = {"alternate": False}

    def encode_only() -> int:
        encode_message(module, base_buffer, leg_count=2, tag_count=2, text_size=32)
        return 0

    def decode_only() -> int:
        return decode_message(module, base_buffer)

    def round_trip() -> int:
        encode_message(module, base_buffer, leg_count=2, tag_count=2, text_size=32)
        return decode_message(module, base_buffer)

    def group_heavy() -> int:
        encode_message(module, base_buffer, leg_count=8, tag_count=4, text_size=64)
        return decode_message(module, base_buffer)

    def vardata_heavy() -> int:
        encode_message(module, base_buffer, leg_count=2, tag_count=1, text_size=200)
        return decode_message(module, base_buffer)

    def branch_heavy() -> int:
        branch_state["alternate"] = not branch_state["alternate"]
        if branch_state["alternate"]:
            encode_message(module, base_buffer, leg_count=1, tag_count=1, text_size=16)
        else:
            encode_message(module, base_buffer, leg_count=7, tag_count=3, text_size=160)
        return decode_message(module, base_buffer)

    scenarios = [
        (
            "encode_only",
            encode_only,
            Scenario("encode_only", 6000, 300),
        ),
        (
            "decode_only",
            decode_only,
            Scenario("decode_only", 7000, 300),
        ),
        (
            "round_trip",
            round_trip,
            Scenario("round_trip", 5000, 300),
        ),
        (
            "group_heavy",
            group_heavy,
            Scenario("group_heavy", 2000, 150),
        ),
        (
            "vardata_heavy",
            vardata_heavy,
            Scenario("vardata_heavy", 2500, 150),
        ),
        (
            "branch_heavy",
            branch_heavy,
            Scenario("branch_heavy", 2500, 150),
        ),
    ]

    results: dict[str, dict[str, float]] = {}
    for name, fn, scenario in scenarios:
        results[name] = run_scenario(fn, scenario, measure_allocations=args.measure_allocations)

    payload = {
        "generated_at": datetime.now(UTC).isoformat(),
        "machine": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "processor": platform.processor(),
        },
        "setup": {
            **setup_timing,
            "initial_encode_ms": (warmup_end - warmup_start) / 1_000_000.0,
        },
        "schema": str(schema_path),
        "results": results,
    }

    out_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(out_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
