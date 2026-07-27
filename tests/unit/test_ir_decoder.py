from __future__ import annotations

import struct
from pathlib import Path

import pytest

from pysbe.ir import IrDecodeError, Signal, decode_ir


def _var(value: bytes) -> bytes:
    return struct.pack("<H", len(value)) + value


def _token(
    signal: int,
    name: str,
    *,
    component_count: int = 1,
    primitive: int = 0,
) -> bytes:
    fixed = struct.pack(
        "<iiiiiBBBBi",
        0,
        0,
        -1,
        0,
        component_count,
        signal,
        primitive,
        0,
        0,
        0,
    )
    values = [name.encode(), b"", b"", b"", b"", b"", b"", b"", b"", b"", b"", b""]
    return fixed + b"".join(_var(value) for value in values)


def _minimal_ir(*, ir_version: int = 0) -> bytes:
    frame = struct.pack("<iii", 7, ir_version, 3)
    frame += _var(b"example") + _var(b"") + _var(b"1.0")
    return frame + b"".join(
        (
            _token(3, "messageHeader", component_count=3),
            _token(17, "blockLength", primitive=7),
            _token(4, "messageHeader", component_count=3),
        )
    )


def test_decode_ir_accepts_bytes_and_file(tmp_path: Path) -> None:
    payload = _minimal_ir()
    decoded = decode_ir(payload)
    assert decoded.id == 7
    assert decoded.version == 3
    assert decoded.package_name == "example"
    assert [token.signal for token in decoded.header_tokens] == [
        Signal.BEGIN_COMPOSITE,
        Signal.ENCODING,
        Signal.END_COMPOSITE,
    ]

    path = tmp_path / "schema.sbeir"
    path.write_bytes(payload)
    assert decode_ir(path).header_tokens == decoded.header_tokens


@pytest.mark.parametrize("length", [0, 1, 11, 12, 20, 40, 80])
def test_decode_ir_rejects_truncation(length: int) -> None:
    with pytest.raises(IrDecodeError, match="truncated"):
        decode_ir(_minimal_ir()[:length])


def test_decode_ir_rejects_unknown_ir_version() -> None:
    with pytest.raises(IrDecodeError, match="unknown IR version"):
        decode_ir(_minimal_ir(ir_version=1))


def test_decode_ir_rejects_unknown_token_enum() -> None:
    payload = bytearray(_minimal_ir())
    frame_length = 12 + 2 + 7 + 2 + 0 + 2 + 3
    payload[frame_length + 20] = 99
    with pytest.raises(IrDecodeError, match="unknown IR enum"):
        decode_ir(payload)


def test_decode_ir_rejects_malformed_variable_length() -> None:
    payload = bytearray(_minimal_ir())
    payload[12:14] = struct.pack("<H", 65535)
    with pytest.raises(IrDecodeError, match="truncated packageName"):
        decode_ir(payload)


def test_decode_ir_rejects_invalid_component_count() -> None:
    payload = bytearray(_minimal_ir())
    frame_length = 12 + 2 + 7 + 2 + 0 + 2 + 3
    payload[frame_length + 16 : frame_length + 20] = struct.pack("<i", 2)
    with pytest.raises(IrDecodeError):
        decode_ir(payload)
