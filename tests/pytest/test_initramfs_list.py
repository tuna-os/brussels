"""scripts/initramfs-list.py must fail on truncated input, not list part of it."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "initramfs-list.py"


def entry(name, body=b""):
    fields = [0] * 13
    fields[6], fields[11] = len(body), len(name) + 1
    record = b"070701" + b"".join(b"%08x" % f for f in fields) + name.encode() + b"\0"
    record += b"\0" * (-len(record) % 4)
    return record + body + b"\0" * (-len(body) % 4)


FILE = entry("usr/lib/a", b"data")
ARCHIVE = FILE + entry("TRAILER!!!")


def zstd(data):
    if not shutil.which("zstd"):
        pytest.skip("zstd is not installed")
    return subprocess.run(["zstd", "-qc"], input=data, stdout=subprocess.PIPE, check=True).stdout


def run(tmp_path, data):
    image = tmp_path / "initramfs.img"
    image.write_bytes(data)
    return subprocess.run([sys.executable, "-I", str(SCRIPT), str(image)],
                          capture_output=True, text=True)


@pytest.mark.parametrize("data", [
    b"bad",
    ARCHIVE + b"bad",
    ARCHIVE + b"\0" * 8 + b"070701",
    FILE,
    FILE + b"bad",
    ARCHIVE[:-20],
], ids=["short", "trailing", "partial-header", "no-trailer", "no-trailer-tail", "cut-trailer"])
@pytest.mark.parametrize("compressed", [False, True], ids=["plain", "zstd"])
def test_truncated_input_is_rejected(tmp_path, data, compressed):
    result = run(tmp_path, zstd(data) if compressed else data)
    assert result.returncode != 0
    assert "cpio" in result.stderr


def with_field(archive, start, field):
    """ARCHIVE with the 8-byte header field at offset start of the first entry replaced."""
    assert len(field) == 8
    return archive[:start] + field + archive[start + 8:]


# newc header offsets: filesize at 54, namesize at 94.
@pytest.mark.parametrize("data", [
    with_field(ARCHIVE, 94, b"-0000200"),
    with_field(ARCHIVE, 54, b"-0000200"),
    with_field(ARCHIVE, 94, b"+000000a"),
    with_field(ARCHIVE, 54, b" 0000004"),
    with_field(ARCHIVE, 54, b"0x000004"),
    with_field(ARCHIVE, 54, b"0000_004"),
    with_field(ARCHIVE, 94, b"0000000g"),
], ids=["neg-namesize", "neg-filesize", "plus-namesize", "space-filesize", "0x-filesize",
        "underscore-filesize", "non-hex-namesize"])
@pytest.mark.parametrize("compressed", [False, True], ids=["plain", "zstd"])
def test_malformed_size_fields_are_rejected(tmp_path, data, compressed):
    result = run(tmp_path, zstd(data) if compressed else data)
    assert result.returncode != 0
    # The field check itself must fire, not a later offset error it would also cause.
    assert "bad cpio header field" in result.stderr


def test_valid_archives_are_listed(tmp_path):
    padding = b"\0" * 512
    result = run(tmp_path, ARCHIVE + padding + zstd(ARCHIVE + padding))
    assert result.returncode == 0, result.stderr
    assert result.stdout == "# segment 1 uncompressed\nusr/lib/a\n# segment 2 zstd\nusr/lib/a\n"
