#!/usr/bin/python3
"""Log a user in through greetd's IPC socket and start the xfwl4 session.

Run as root inside the guest. Exit 0 once greetd reports success for
start_session; the session is then expected to appear as an xfwl4 process.
Usage: greetd-login-check.py <user> <password> <session command...>
"""
import glob
import json
import os
import socket
import struct
import sys


def recv_exact(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise EOFError("greetd closed the socket")
        buf += chunk
    return buf


def send(sock, msg):
    data = json.dumps(msg).encode()
    sock.sendall(struct.pack("=I", len(data)) + data)
    (n,) = struct.unpack("=I", recv_exact(sock, 4))
    return json.loads(recv_exact(sock, n))


def main():
    user, password, *cmd = sys.argv[1:]
    sock = socket.socket(socket.AF_UNIX)
    # greetd puts its PID in the name of the socket.
    path = os.environ.get("GREETD_SOCK") or max(glob.glob("/run/greetd*.sock"), key=os.path.getmtime)
    sock.connect(path)
    resp = send(sock, {"type": "create_session", "username": user})
    while resp["type"] == "auth_message":
        if resp["auth_message_type"] in ("secret", "visible"):
            resp = send(sock, {"type": "post_auth_message_response", "response": password})
        else:
            resp = send(sock, {"type": "post_auth_message_response"})
    if resp["type"] != "success":
        print("greetd login failed:", resp, file=sys.stderr)
        return 1
    resp = send(sock, {"type": "start_session", "cmd": cmd, "env": ["XDG_SESSION_TYPE=wayland"]})
    if resp["type"] != "success":
        print("greetd start_session failed:", resp, file=sys.stderr)
        return 1
    print("GREETD_LOGIN_OK")
    return 0


sys.exit(main())
