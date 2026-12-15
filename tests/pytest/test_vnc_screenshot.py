"""Tests for scripts/vnc-screenshot.py (minimal RFB framebuffer capture)."""

from __future__ import annotations

import importlib.util
import socket
import struct
import threading
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "vnc-screenshot.py"

_SPEC = importlib.util.spec_from_file_location("vnc_screenshot", SCRIPT)
assert _SPEC and _SPEC.loader
vnc_screenshot = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(vnc_screenshot)


def _recv_exact(conn: socket.socket, size: int) -> bytes:
    buf = bytearray()
    while len(buf) < size:
        chunk = conn.recv(size - len(buf))
        if not chunk:
            raise EOFError("client closed")
        buf.extend(chunk)
    return bytes(buf)


def _serve_once(srv: socket.socket, width: int, height: int, rects: list[tuple[int, int, int, int, bytes]]) -> None:
    conn, _ = srv.accept()
    with conn:
        conn.sendall(b"RFB 003.008\n")
        assert _recv_exact(conn, 12) == b"RFB 003.008\n"
        conn.sendall(b"\x01\x01")  # 1 security type: None (1)
        assert _recv_exact(conn, 1) == b"\x01"
        conn.sendall(struct.pack(">I", 0))  # SecurityResult OK
        assert _recv_exact(conn, 1) == b"\x01"  # ClientInit
        conn.sendall(struct.pack(">HH16sI", width, height, b"\x00" * 16, 4) + b"test")

        # SetPixelFormat (20 bytes), SetEncodings (8 bytes), FramebufferUpdateRequest (10 bytes)
        assert _recv_exact(conn, 20)[0] == 0
        set_enc = _recv_exact(conn, 8)
        assert set_enc[0] == 2
        req = _recv_exact(conn, 10)
        assert req[0] == 3

        # Send a Bell message before the FramebufferUpdate to verify skipping.
        conn.sendall(b"\x02")
        conn.sendall(struct.pack(">BBH", 0, 0, len(rects)))
        for rx, ry, rw, rh, rgbx in rects:
            conn.sendall(struct.pack(">HHHHi", rx, ry, rw, rh, 0))
            conn.sendall(rgbx)


def test_capture_ppm_unix_socket_multi_rect(tmp_path):
    sock_path = tmp_path / "vnc.sock"
    out_ppm = tmp_path / "shot.ppm"

    # 2x2 image split into two 2x1 horizontal stripes:
    # row 0: red (255, 0, 0), green (0, 255, 0)
    # row 1: blue (0, 0, 255), white (255, 255, 255)
    top = bytes([255, 0, 0, 0, 0, 255, 0, 0])
    bot = bytes([0, 0, 255, 0, 255, 255, 255, 0])
    rects = [(0, 0, 2, 1, top), (0, 1, 2, 1, bot)]

    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as srv:
        srv.bind(str(sock_path))
        srv.listen(1)
        t = threading.Thread(target=_serve_once, args=(srv, 2, 2, rects), daemon=True)
        t.start()
        w, h = vnc_screenshot.capture_ppm(str(sock_path), out_ppm, timeout=5.0)
        t.join(timeout=5.0)

    assert (w, h) == (2, 2)
    assert out_ppm.read_bytes() == (
        b"P6\n2 2\n255\n"
        b"\xff\x00\x00"
        b"\x00\xff\x00"
        b"\x00\x00\xff"
        b"\xff\xff\xff"
    )


def test_capture_ppm_tcp_rejects_non_raw_encoding(tmp_path):
    out_ppm = tmp_path / "shot.ppm"
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as srv:
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]

        def serve_bad():
            conn, _ = srv.accept()
            with conn:
                conn.sendall(b"RFB 003.008\n")
                _recv_exact(conn, 12)
                conn.sendall(b"\x01\x01")
                _recv_exact(conn, 1)
                conn.sendall(struct.pack(">I", 0))
                _recv_exact(conn, 1)
                conn.sendall(struct.pack(">HH16sI", 1, 1, b"\x00" * 16, 0))
                _recv_exact(conn, 38)
                conn.sendall(struct.pack(">BBH", 0, 0, 1))
                conn.sendall(struct.pack(">HHHHi", 0, 0, 1, 1, 5))

        t = threading.Thread(target=serve_bad, daemon=True)
        t.start()
        with pytest.raises(RuntimeError, match="Unsupported VNC encoding"):
            vnc_screenshot.capture_ppm(f"127.0.0.1:{port}", out_ppm, timeout=5.0)
        t.join(timeout=5.0)
    assert not out_ppm.exists()
