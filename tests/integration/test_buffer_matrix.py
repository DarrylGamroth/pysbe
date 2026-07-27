from __future__ import annotations

import mmap

import numpy as np
import pytest

from pysbe.runtime import BufferBoundsError, BufferTypeError, to_memoryview


def test_decode_buffer_surfaces_and_mutability() -> None:
    assert to_memoryview(bytes(8)).readonly
    assert to_memoryview(bytearray(8), writable=True).readonly is False
    assert to_memoryview(memoryview(bytes(8))).readonly

    array = np.zeros(8, dtype=np.uint8)
    assert to_memoryview(array, writable=True).obj is not None
    array.flags.writeable = False
    with pytest.raises(BufferTypeError, match="read-only"):
        to_memoryview(array, writable=True)


def test_mmap_and_noncontiguous_buffers() -> None:
    with mmap.mmap(-1, 16) as mapped:
        view = to_memoryview(mapped, writable=True)
        view[0] = 17
        assert mapped[0] == 17
        view.release()

    with pytest.raises(BufferTypeError, match="contiguous"):
        to_memoryview(memoryview(bytearray(8))[::2])


def test_readonly_encode_and_negative_bounds_fail() -> None:
    with pytest.raises(BufferTypeError, match="read-only"):
        to_memoryview(bytes(8), writable=True)

    from pysbe.runtime import ensure_capacity

    with pytest.raises(BufferBoundsError, match="negative"):
        ensure_capacity(memoryview(bytes(8)), -1, 1)
