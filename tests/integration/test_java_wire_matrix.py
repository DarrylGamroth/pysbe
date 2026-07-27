from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

from pysbe.generate import generate
from pysbe.interop.java import (
    JavaInteropUnavailable,
    _compile_tool,
    _generate_java_code,
    _run_tool,
    find_java_prerequisites,
)

JAVA_TOOL = """
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import org.agrona.concurrent.UnsafeBuffer;
import pysbe.wire.*;

public final class InteropFixtureTool {
    public static void main(final String[] args) throws Exception {
        if ("encode".equals(args[0])) { encode(Path.of(args[1])); }
        else { verify(Path.of(args[1])); }
    }

    private static void encode(final Path path) throws Exception {
        final byte[] bytes = new byte[512];
        final UnsafeBuffer buffer = new UnsafeBuffer(bytes);
        final OrderEncoder encoder = new OrderEncoder();
        encoder.wrapAndApplyHeader(buffer, 0, new MessageHeaderEncoder());
        encoder.sequence(0x1122334455667788L);
        encoder.side(Side.Buy);
        encoder.flags().urgent(true).hidden(true);
        encoder.code("AB");
        encoder.future(4_000_000_000L);
        final OrderEncoder.ItemsEncoder items = encoder.itemsCount(2);
        items.next().quantity(-7).note("first");
        items.next().quantity(42).note("second");
        encoder.text("héllo");
        Files.write(path, Arrays.copyOf(bytes,
            MessageHeaderEncoder.ENCODED_LENGTH + encoder.encodedLength()));
    }

    private static void verify(final Path path) throws Exception {
        final byte[] bytes = Files.readAllBytes(path);
        final UnsafeBuffer buffer = new UnsafeBuffer(bytes);
        final MessageHeaderDecoder header = new MessageHeaderDecoder();
        header.wrap(buffer, 0);
        if (header.templateId() != OrderDecoder.TEMPLATE_ID ||
            header.schemaId() != OrderDecoder.SCHEMA_ID) {
            throw new IllegalStateException("header mismatch");
        }
        final OrderDecoder decoder = new OrderDecoder();
        decoder.wrap(buffer, MessageHeaderDecoder.ENCODED_LENGTH,
            header.blockLength(), header.version());
        if (decoder.sequence() != 0x1122334455667788L ||
            decoder.side() != Side.Buy ||
            !decoder.flags().urgent() || !decoder.flags().hidden() ||
            !"AB".equals(decoder.code()) ||
            decoder.future() != 4_000_000_000L) {
            throw new IllegalStateException("fixed field mismatch");
        }
        final OrderDecoder.ItemsDecoder items = decoder.items();
        if (!items.hasNext() || items.next().quantity() != -7 ||
            !"first".equals(items.note()) ||
            !items.hasNext() || items.next().quantity() != 42 ||
            !"second".equals(items.note()) || items.hasNext()) {
            throw new IllegalStateException("group mismatch");
        }
        if (!"héllo".equals(decoder.text())) {
            throw new IllegalStateException("variable data mismatch");
        }
    }
}
""".strip()

PRIMITIVES_JAVA_TOOL = """
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import org.agrona.concurrent.UnsafeBuffer;
import pysbe.primitives.*;

public final class InteropFixtureTool {
    public static void main(final String[] args) throws Exception {
        if ("encode".equals(args[0])) { encode(Path.of(args[1])); }
        else { verify(Path.of(args[1])); }
    }
    private static void encode(final Path path) throws Exception {
        final byte[] bytes = new byte[256];
        final UnsafeBuffer buffer = new UnsafeBuffer(bytes);
        final PrimitivesEncoder e = new PrimitivesEncoder();
        e.wrapAndApplyHeader(buffer, 0, new MessageHeaderEncoder())
            .charValue((byte)'Z').int8Value((byte)-127).uint8Value((short)254)
            .int16Value((short)-32767).uint16Value(65534)
            .int32Value(-2147483647).uint32Value(4294967294L)
            .int64Value(Long.MIN_VALUE + 1).uint64Value(Long.MAX_VALUE)
            .floatValue(-123.5f).doubleValue(1.25)
            .optionalValue(65535).putArrayValue(1, 32768, 65534);
        Files.write(path, Arrays.copyOf(bytes,
            MessageHeaderEncoder.ENCODED_LENGTH + e.encodedLength()));
    }
    private static void verify(final Path path) throws Exception {
        final byte[] bytes = Files.readAllBytes(path);
        final UnsafeBuffer buffer = new UnsafeBuffer(bytes);
        final MessageHeaderDecoder h = new MessageHeaderDecoder().wrap(buffer, 0);
        final PrimitivesDecoder d = new PrimitivesDecoder().wrap(
            buffer, MessageHeaderDecoder.ENCODED_LENGTH, h.blockLength(), h.version());
        if (d.charValue() != (byte)'Z' || d.int8Value() != (byte)-127 ||
            d.uint8Value() != (short)254 || d.int16Value() != (short)-32767 ||
            d.uint16Value() != 65534 || d.int32Value() != -2147483647 ||
            d.uint32Value() != 4294967294L || d.int64Value() != Long.MIN_VALUE + 1 ||
            d.uint64Value() != Long.MAX_VALUE || Float.compare(d.floatValue(), -123.5f) != 0 ||
            Double.compare(d.doubleValue(), 1.25) != 0 ||
            d.optionalValue() != PrimitivesDecoder.optionalValueNullValue() ||
            d.constantValue() != 17 || d.arrayValue(0) != 1 ||
            d.arrayValue(1) != 32768 || d.arrayValue(2) != 65534) {
            throw new IllegalStateException("primitive matrix mismatch");
        }
    }
}
""".strip()


def _load(path: Path):
    spec = importlib.util.spec_from_file_location("generated_wire_matrix", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.integration
def test_bidirectional_java_wire_matrix_and_canonical_bytes(tmp_path: Path) -> None:
    prereq = find_java_prerequisites()
    if prereq is None:
        pytest.skip("java/javac/sbe-all jar unavailable")
    schema = (
        Path(__file__).resolve().parents[1]
        / "fixtures"
        / "schemas"
        / "java-wire-matrix.xml"
    )
    module = _load(generate(schema, tmp_path / "python").output_path)

    generated_java = tmp_path / "generated-java"
    tool = tmp_path / "InteropFixtureTool.java"
    classes = tmp_path / "classes"
    _generate_java_code(prereq, schema, generated_java)
    tool.write_text(JAVA_TOOL, encoding="utf-8")
    try:
        classpath = _compile_tool(prereq, generated_java, tool, classes)
    except subprocess.CalledProcessError as exc:
        raise JavaInteropUnavailable(exc.stderr) from exc

    java_payload = tmp_path / "java.bin"
    _run_tool(prereq, classpath, "encode", java_payload)
    decoder = module.OrderDecoder.wrap(java_payload.read_bytes())
    assert decoder.sequence() == 0x1122334455667788
    assert decoder.side() is module.Side.BUY
    assert decoder.flags() == module.Flags.URGENT | module.Flags.HIDDEN
    assert decoder.code_as_str() == "AB"
    assert decoder.future() == 4_000_000_000
    items = decoder.items()
    first = next(items)
    assert (first.quantity(), first.note_as_str()) == (-7, "first")
    second = next(items)
    assert (second.quantity(), second.note_as_str()) == (42, "second")
    assert decoder.text_as_str() == "héllo"

    buffer = bytearray(512)
    encoder = module.OrderEncoder.wrap_and_apply_header(buffer)
    encoder.sequence_set(0x1122334455667788)
    encoder.side_set(module.Side.BUY)
    encoder.flags_set(module.Flags.URGENT | module.Flags.HIDDEN)
    encoder.code_set_str("AB")
    encoder.future_set(4_000_000_000)
    items_encoder = encoder.items_begin(2)
    items_encoder.next().quantity_set(-7).note_set("first")
    items_encoder.next().quantity_set(42).note_set("second")
    encoder.text_set("héllo")
    python_payload = tmp_path / "python.bin"
    python_payload.write_bytes(bytes(buffer[: encoder.position_ptr.value]))

    _run_tool(prereq, classpath, "verify", python_payload)
    assert python_payload.read_bytes() == java_payload.read_bytes()


@pytest.mark.integration
def test_bidirectional_java_primitive_boundaries_and_big_endian(
    tmp_path: Path,
) -> None:
    prereq = find_java_prerequisites()
    if prereq is None:
        pytest.skip("java/javac/sbe-all jar unavailable")
    schema = (
        Path(__file__).resolve().parents[1]
        / "fixtures"
        / "schemas"
        / "java-primitives-big-endian.xml"
    )
    module = _load(generate(schema, tmp_path / "python").output_path)
    generated_java = tmp_path / "generated-java"
    tool = tmp_path / "InteropFixtureTool.java"
    classes = tmp_path / "classes"
    _generate_java_code(prereq, schema, generated_java)
    tool.write_text(PRIMITIVES_JAVA_TOOL, encoding="utf-8")
    classpath = _compile_tool(prereq, generated_java, tool, classes)

    java_payload = tmp_path / "java.bin"
    _run_tool(prereq, classpath, "encode", java_payload)
    decoder = module.PrimitivesDecoder.wrap(java_payload.read_bytes())
    assert (
        decoder.charValue(),
        decoder.int8Value(),
        decoder.uint8Value(),
        decoder.int16Value(),
        decoder.uint16Value(),
        decoder.int32Value(),
        decoder.uint32Value(),
        decoder.int64Value(),
        decoder.uint64Value(),
        decoder.floatValue(),
        decoder.doubleValue(),
    ) == (
        ord("Z"),
        -127,
        254,
        -32767,
        65534,
        -2147483647,
        4294967294,
        -(2**63) + 1,
        2**63 - 1,
        -123.5,
        1.25,
    )
    assert decoder.optionalValue_or_none() is None
    assert decoder.constantValue() == 17
    assert list(decoder.arrayValue()) == [1, 32768, 65534]

    buffer = bytearray(256)
    encoder = module.PrimitivesEncoder.wrap_and_apply_header(buffer)
    assert (
        encoder.charValue_set(ord("Z"))
        .int8Value_set(-127)
        .uint8Value_set(254)
        .int16Value_set(-32767)
        .uint16Value_set(65534)
        .int32Value_set(-2147483647)
        .uint32Value_set(4294967294)
        .int64Value_set(-(2**63) + 1)
        .uint64Value_set(2**63 - 1)
        .floatValue_set(-123.5)
        .doubleValue_set(1.25)
        .optionalValue_set(None)
        .arrayValue_set([1, 32768, 65534])
        is encoder
    )
    python_payload = tmp_path / "python.bin"
    python_payload.write_bytes(
        bytes(buffer[: module.HEADER_SIZE + module.PrimitivesEncoder.BLOCK_LENGTH])
    )
    _run_tool(prereq, classpath, "verify", python_payload)
    assert python_payload.read_bytes() == java_payload.read_bytes()
