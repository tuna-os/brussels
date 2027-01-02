#!/usr/bin/python3
"""List the paths in an initramfs: concatenated newc cpio archives, each
uncompressed or zstd-compressed, as oci/initramfs/image.bst writes them (the
microcode archive first, then the zstd one).

    initramfs-list.py <initramfs.img>

Prints one line per segment, "# segment <n> <uncompressed|zstd>", then that
segment's paths. Needs only python3 and, for zstd segments, zstd.
"""
import subprocess
import sys

ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"
HEX_DIGITS = frozenset(b"0123456789abcdefABCDEF")


def hex_field(data, start):
    """The 8-digit hex number at data[start:start + 8] of a newc header. int() alone
    would also take a sign, spaces, underscores and a 0x prefix."""
    field = data[start:start + 8]
    if len(field) != 8 or not HEX_DIGITS.issuperset(field):
        raise ValueError(f"bad cpio header field at {start}: {field!r}")
    return int(field, 16)


def entries(data):
    """Yield (name, end offset) for each newc entry; stop after TRAILER!!!."""
    offset = 0
    while offset + 110 <= len(data):
        if data[offset:offset + 6] not in (b"070701", b"070702"):
            raise ValueError(f"no cpio header at {offset}")
        namesize = hex_field(data, offset + 94)
        filesize = hex_field(data, offset + 54)
        if namesize == 0 or offset + 110 + namesize > len(data):
            raise ValueError(f"truncated cpio entry name at {offset}")
        name = data[offset + 110:offset + 110 + namesize - 1].decode(errors="replace")
        offset = (offset + 110 + namesize + 3) & ~3
        if offset + filesize > len(data):
            raise ValueError(f"truncated cpio entry data for {name!r} at {offset}")
        offset = (offset + filesize + 3) & ~3
        if name == "TRAILER!!!":
            return offset
        yield name
    raise ValueError(f"truncated cpio archive: no TRAILER!!! after offset {offset}")


def segments(data):
    n = 0
    while data:
        data = data.lstrip(b"\0")
        if not data:
            return
        n += 1
        if data.startswith(ZSTD_MAGIC):
            try:
                plain = subprocess.run(["zstd", "-dc"], input=data, stdout=subprocess.PIPE,
                                       stderr=subprocess.DEVNULL, check=True).stdout
            except subprocess.CalledProcessError as error:
                raise ValueError(f"cpio segment {n}: zstd cannot decompress it (exit {error.returncode})") from None
            yield n, "zstd", plain
            # zstd -dc decodes every concatenated frame: nothing follows.
            return
        gen = entries(data)
        names = []
        while True:
            try:
                names.append(next(gen))
            except StopIteration as stop:
                end = stop.value
                break
        yield n, "uncompressed", names
        data = data[end:]


def main():
    data = open(sys.argv[1], "rb").read()
    for n, kind, content in segments(data):
        print(f"# segment {n} {kind}")
        if kind == "zstd":
            rest = content
            while rest:
                rest = rest.lstrip(b"\0")
                if not rest:
                    break
                gen = entries(rest)
                while True:
                    try:
                        print(next(gen))
                    except StopIteration as stop:
                        end = stop.value
                        break
                rest = rest[end:]
        else:
            print("\n".join(content))


if __name__ == "__main__":
    main()
