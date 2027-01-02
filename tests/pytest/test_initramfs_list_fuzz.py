"""Property tests for scripts/initramfs-list.py, a parser of binary newc cpio images (#523).

The images are built in oci/initramfs/image.bst and read in CI, so no byte
sequence may make the parser raise anything but a ValueError that says "cpio",
or run without end.
"""

import contextlib
import importlib.util
import io
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

pytest.importorskip("hypothesis")

from hypothesis import example, given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

from test_initramfs_list import ARCHIVE, entry, zstd  # noqa: E402

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "initramfs-list.py"
spec = importlib.util.spec_from_file_location("scripts.initramfs_list", SCRIPT)
initramfs_list = importlib.util.module_from_spec(spec)
spec.loader.exec_module(initramfs_list)

BOUNDED = settings(max_examples=200, deadline=None)

HEADER = 110
# Field values that int(..., 16) accepts or rejects in surprising ways.
FIELDS = (b"00000000", b"ffffffff", b"-0000001", b"+0000001", b" 0000001", b"0x000001", b"0000_001", b"0000000g",
          b"\xff" * 8, b"\x00" * 8, b"\xd9\xa1" * 4)

# ASCII: entry() sizes the name in characters, not bytes.
NAMES = st.text(st.characters(min_codepoint=1, max_codepoint=127), max_size=12)
BODIES = st.binary(max_size=9)
VALID = st.lists(st.tuples(NAMES, BODIES), max_size=4).map(
    lambda files: b"".join(entry(name, body) for name, body in files) + entry("TRAILER!!!"))


@st.composite
def mutated(draw):
    """A valid archive with header fields overwritten, bytes flipped, and a cut end."""
    data = bytearray(draw(VALID))
    for _ in range(draw(st.integers(0, 3))):
        start = draw(st.integers(0, len(data)))
        data[start:start + 8] = draw(st.one_of(st.sampled_from(FIELDS), st.binary(max_size=8)))
    for _ in range(draw(st.integers(0, 3))):
        if data:
            data[draw(st.integers(0, len(data) - 1))] = draw(st.integers(0, 255))
    if draw(st.booleans()):
        del data[draw(st.integers(0, len(data))):]
    return draw(st.sampled_from((b"", b"\0" * 7))) + bytes(data)


# Arbitrary bytes, and bytes that start like archives and reach the field parsing.
DATA = st.one_of(
    st.binary(max_size=600),
    st.binary(max_size=300).map(lambda tail: b"070701" + tail),
    mutated(),
)


def assert_cpio_error(error):
    assert "cpio" in str(error), f"ValueError without 'cpio': {error!r}"


def listed(data):
    """The names entries() yields, or None when it rejects data. Every entry takes at
    least one header, so more names than that means the parser does not advance."""
    names = []
    try:
        for name in initramfs_list.entries(data):
            names.append(name)
            assert len(names) <= len(data) // HEADER, "entries() does not advance through the archive"
    except ValueError as error:
        assert_cpio_error(error)
        return None
    return names


@BOUNDED
@example(ARCHIVE)
@example(b"070701" + b"-0000001" * 13 + b"a\0\0\0")
@example(b"070701" + b"0000000g" * 13 + b"a\0\0\0")
@example(entry("a") + b"070701" + b"\xff" * 104)
@given(DATA)
def test_entries_yields_names_or_rejects_as_cpio(data):
    names = listed(data)
    if names is not None:
        assert all(isinstance(name, str) for name in names)


@BOUNDED
@given(st.lists(st.tuples(NAMES, BODIES), max_size=4))
def test_entries_lists_what_a_valid_archive_holds(files):
    data = b"".join(entry(name, body) for name, body in files) + entry("TRAILER!!!")
    assert listed(data) == [name for name, _ in files]


@BOUNDED
@example(ARCHIVE + b"\0" * 8 + ARCHIVE)
@given(st.lists(st.one_of(DATA, st.just(b"\0" * 5)), max_size=3).map(b"".join))
def test_segments_yield_names_or_reject_as_cpio(data):
    count = 0
    try:
        for n, kind, names in initramfs_list.segments(data):
            count += 1
            assert count <= len(data) // HEADER + 1, "segments() does not advance through the image"
            assert n == count
            assert kind == "uncompressed"
            assert all(isinstance(name, str) for name in names)
    except ValueError as error:
        assert_cpio_error(error)


needs_zstd = pytest.mark.skipif(not shutil.which("zstd"), reason="zstd is not installed")


def main_on(data):
    """Run main() on data as its image argument; return stdout."""
    with tempfile.TemporaryDirectory() as tmp:
        image = os.path.join(tmp, "initramfs.img")
        Path(image).write_bytes(data)
        argv, sys.argv = sys.argv, ["initramfs-list.py", image]
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                initramfs_list.main()
        finally:
            sys.argv = argv
    return out.getvalue()


@BOUNDED
@given(DATA)
def test_main_prints_or_rejects_as_cpio(data):
    try:
        main_on(data)
    except ValueError as error:
        assert_cpio_error(error)


@needs_zstd
@BOUNDED
@given(st.one_of(
    mutated().map(zstd),
    st.tuples(DATA, mutated()).map(lambda pair: pair[0] + zstd(pair[1])),
    st.binary(max_size=200).map(lambda tail: initramfs_list.ZSTD_MAGIC + tail),
))
def test_zstd_segments_print_or_reject_as_cpio(data):
    try:
        main_on(data)
    except ValueError as error:
        assert_cpio_error(error)
