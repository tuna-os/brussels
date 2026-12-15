#!/usr/bin/env python3
"""Capture one frame from a QEMU VNC socket and write a binary PPM (P6) image.

QEMU monitor `screendump` returns "Error: no surface" when a guest scans out
through virgl (`virtio-vga-gl` + `egl-headless`), whereas QEMU's VNC server
reads the GL texture back for VNC clients. This helper speaks minimal RFB 3.x
with Raw encoding so CI boot gates need no third-party VNC packages.
"""

from __future__ import annotations

import argparse
import socket
import struct
import sys
from pathlib import Path

RFB_ENCODING_RAW = 0
RFB_SECURITY_NONE = 1


def _recv_exact(sock: socket.socket, size: int) -> bytes:
    """Read exactly `size` bytes from `sock` or raise EOFError."""
    chunks = bytearray()
    while len(chunks) < size:
        chunk = sock.recv(size - len(chunks))
        if not chunk:
            raise EOFError(f"VNC socket closed after {len(chunks)} of {size} bytes")
        chunks.extend(chunk)
    return bytes(chunks)


def _connect(endpoint: str, timeout: float) -> socket.socket:
    """Connect to either a Unix socket path or `host:port`."""
    if ":" in endpoint and not endpoint.startswith("/"):
        host, port_s = endpoint.rsplit(":", 1)
        sock = socket.create_connection((host or "127.0.0.1", int(port_s)), timeout=timeout)
    else:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        sock.connect(endpoint)
    return sock


def _negotiate_rfb(sock: socket.socket) -> tuple[int, int]:
    """Perform RFB handshake, security=None, ClientInit, and ServerInit."""
    banner = _recv_exact(sock, 12)
    if not banner.startswith(b"RFB ") or not banner.endswith(b"\n"):
        raise ValueError(f"Unexpected VNC banner: {banner!r}")

    if banner >= b"RFB 003.008\n":
        sock.sendall(b"RFB 003.008\n")
        num_types = _recv_exact(sock, 1)[0]
        if num_types == 0:
            reason_len = struct.unpack(">I", _recv_exact(sock, 4))[0]
            reason = _recv_exact(sock, reason_len).decode("utf-8", errors="replace")
            raise RuntimeError(f"VNC server rejected connection: {reason}")
        sec_types = _recv_exact(sock, num_types)
        if RFB_SECURITY_NONE not in sec_types:
            raise RuntimeError(f"VNC server does not offer security=None: {list(sec_types)}")
        sock.sendall(bytes([RFB_SECURITY_NONE]))
        result = struct.unpack(">I", _recv_exact(sock, 4))[0]
        if result != 0:
            raise RuntimeError(f"VNC security handshake failed with code {result}")
    elif banner >= b"RFB 003.007\n":
        sock.sendall(b"RFB 003.007\n")
        num_types = _recv_exact(sock, 1)[0]
        if num_types == 0 or RFB_SECURITY_NONE not in _recv_exact(sock, num_types):
            raise RuntimeError("VNC server does not offer security=None")
        sock.sendall(bytes([RFB_SECURITY_NONE]))
    else:
        sock.sendall(b"RFB 003.003\n")
        sec_type = struct.unpack(">I", _recv_exact(sock, 4))[0]
        if sec_type != RFB_SECURITY_NONE:
            raise RuntimeError(f"Unsupported RFB 3.3 security type: {sec_type}")

    sock.sendall(b"\x01")  # ClientInit: shared=1
    server_init = _recv_exact(sock, 24)
    width, height, _pixel_format, name_len = struct.unpack(">HH16sI", server_init)
    if name_len:
        _recv_exact(sock, name_len)
    if width <= 0 or height <= 0:
        raise RuntimeError(f"Invalid VNC framebuffer dimensions: {width}x{height}")
    return width, height


def capture_ppm(endpoint: str, output: Path, timeout: float = 15.0) -> tuple[int, int]:
    """Capture one full framebuffer from `endpoint` and write a P6 PPM file."""
    with _connect(endpoint, timeout) as sock:
        width, height = _negotiate_rfb(sock)

        # Request 32bpp little-endian RGBX (R at byte 0, G at 1, B at 2).
        sock.sendall(struct.pack(">BBBBBBBBHHHBBB3x", 0, 0, 0, 0, 32, 24, 0, 1, 255, 255, 255, 0, 8, 16))
        sock.sendall(struct.pack(">BBHi", 2, 0, 1, RFB_ENCODING_RAW))
        sock.sendall(struct.pack(">BBHHHH", 3, 0, 0, 0, width, height))

        rgb = bytearray(width * height * 3)
        while True:
            msg_type = _recv_exact(sock, 1)[0]
            if msg_type == 0:  # FramebufferUpdate
                _pad, num_rects = struct.unpack(">BH", _recv_exact(sock, 3))
                for _ in range(num_rects):
                    rx, ry, rw, rh, encoding = struct.unpack(">HHHHi", _recv_exact(sock, 12))
                    if encoding != RFB_ENCODING_RAW:
                        raise RuntimeError(f"Unsupported VNC encoding {encoding}; expected Raw (0)")
                    pixels = _recv_exact(sock, rw * rh * 4)
                    rect_rgb = bytearray(rw * rh * 3)
                    rect_rgb[0::3] = pixels[0::4]
                    rect_rgb[1::3] = pixels[1::4]
                    rect_rgb[2::3] = pixels[2::4]
                    if rx == 0 and ry == 0 and rw == width and rh == height:
                        rgb = rect_rgb
                    else:
                        row_bytes = rw * 3
                        for row in range(rh):
                            dst_off = ((ry + row) * width + rx) * 3
                            src_off = row * row_bytes
                            rgb[dst_off : dst_off + row_bytes] = rect_rgb[src_off : src_off + row_bytes]
                break
            if msg_type == 1:  # SetColourMapEntries
                _pad, _first, ncolors = struct.unpack(">BHH", _recv_exact(sock, 5))
                _recv_exact(sock, ncolors * 6)
            elif msg_type == 2:  # Bell
                continue
            elif msg_type == 3:  # ServerCutText
                (_pad0, _pad1, _pad2, length) = struct.unpack(">BBBI", _recv_exact(sock, 7))
                _recv_exact(sock, length)
            else:
                raise RuntimeError(f"Unsupported VNC server message type: {msg_type}")

    header = f"P6\n{width} {height}\n255\n".encode("ascii")
    output.write_bytes(header + rgb)
    return width, height


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Capture a VNC framebuffer to PPM (P6)")
    parser.add_argument("endpoint", help="Unix socket path or host:port")
    parser.add_argument("output", type=Path, help="Destination PPM file")
    parser.add_argument("--timeout", type=float, default=15.0, help="Socket timeout in seconds")
    args = parser.parse_args(argv)
    capture_ppm(args.endpoint, args.output, timeout=args.timeout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
