#!/usr/bin/python3
"""Log a user in through greetd's IPC socket and start the xfwl4 session.

Run as root inside the guest. Exit 0 once greetd reports success for
start_session; the session is then expected to appear as an xfwl4 process.
Usage: greetd-login-check.py <user> <password> <session command...>
"""
import json
import os
import socket
import struct
import sys


def send(sock, msg):
    data = json.dumps(msg).encode()
    sock.sendall(struct.pack("=I", len(data)) + data)
    (n,) = struct.unpack("=I", sock.recv(4))
    buf = b""
    while len(buf) < n:
        buf += sock.recv(n - len(buf))
    return json.loads(buf)


def main():
    user, password, *cmd = sys.argv[1:]
    sock = socket.socket(socket.AF_UNIX)
    sock.connect(os.environ.get("GREETD_SOCK", "/run/greetd.sock"))
    resp = send(sock, {"type": "create_session", "username": user})
    while resp["type"] == "auth_message":
        if resp["auth_message_type"] in ("secret", "visible"):
            resp = send(sock, {"type": "post_auth_message_response", "response": password})
        else:
            resp = send(sock, {"type": "post_auth_message_response"})
    if resp["type"] != "success":
        print("greetd login failed:", resp, file=sys.stderr)
        return 1
    resp = send(sock, {"type": "start_session", "cmd": cmd, "env": []})
    if resp["type"] != "success":
        print("greetd start_session failed:", resp, file=sys.stderr)
        return 1
    print("GREETD_LOGIN_OK")
    return 0


sys.exit(main())
