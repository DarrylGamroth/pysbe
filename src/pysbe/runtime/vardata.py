"""Variable-length data read/write helpers."""

from __future__ import annotations

import struct

from pysbe.runtime.buffer import BufferLike, ensure_capacity, slice_view, to_memoryview
from pysbe.runtime.primitives import primitive_size, read_primitive


def read_vardata_fast(
    buffer: BufferLike,
    position: int,
    *,
    length_struct: struct.Struct,
    length_size: int,
) -> tuple[memoryview, int]:
    """Read var-data with prebound length struct and size."""

    if isinstance(buffer, memoryview):
        if buffer.ndim == 1 and buffer.itemsize == 1 and buffer.format == "B":
            view = buffer
        else:
            view = buffer.cast("B")
    else:
        view = to_memoryview(buffer, writable=False)
    ensure_capacity(view, position, length_size)
    length = int(length_struct.unpack_from(view, position)[0])
    data_offset = position + length_size
    ensure_capacity(view, data_offset, length)
    return view[data_offset : data_offset + length], data_offset + length


def write_vardata_fast(
    buffer: BufferLike,
    position: int,
    data: bytes | bytearray | memoryview,
    *,
    length_struct: struct.Struct,
    length_size: int,
) -> int:
    """Write var-data with prebound length struct and size."""

    target = to_memoryview(buffer, writable=True)
    source = (
        data
        if isinstance(data, memoryview)
        and data.ndim == 1
        and data.itemsize == 1
        and data.format == "B"
        else to_memoryview(data, writable=False)
    )
    length = len(source)
    encoded_length = length_struct.pack(length)
    data_offset = position + length_size
    ensure_capacity(target, position, length_size + length)
    target[position:data_offset] = encoded_length
    target[data_offset : data_offset + length] = source
    return data_offset + length


def read_vardata(
    buffer: BufferLike,
    position: int,
    *,
    length_type: str = "uint8",
    byte_order: str = "littleEndian",
) -> tuple[memoryview, int]:
    """Read var-data at position and return `(view, next_position)`."""

    length_size = primitive_size(length_type)
    length = int(read_primitive(buffer, position, length_type, byte_order=byte_order))
    view = to_memoryview(buffer, writable=False)
    data_offset = position + length_size
    return slice_view(view, data_offset, length), data_offset + length


def write_vardata(
    buffer: BufferLike,
    position: int,
    data: bytes | bytearray | memoryview,
    *,
    length_type: str = "uint8",
    byte_order: str = "littleEndian",
) -> int:
    """Write var-data at position and return next position."""

    target = to_memoryview(buffer, writable=True)
    source = to_memoryview(data, writable=False)
    length = len(source)

    length_size = primitive_size(length_type)
    prefix = ("<" if byte_order == "littleEndian" else ">") + {
        "uint8": "B",
        "uint16": "H",
        "uint32": "I",
    }[length_type]
    encoded_length = struct.pack(prefix, length)
    data_offset = position + length_size
    ensure_capacity(target, position, length_size + length)
    target[position:data_offset] = encoded_length
    target[data_offset : data_offset + length] = source
    return data_offset + length
