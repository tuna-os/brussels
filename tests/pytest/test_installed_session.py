"""The installed system must let a user in through greetd and start XFCE
(brussels#160). The script runs with a fake sshpass."""

import os
import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]

FAKE_SSHPASS = """#!/usr/bin/bash
case "$*" in
    *greetd.service*) echo "$FAKE_GREETD" ;;
    *xfwl4.desktop*) echo "xfwl4 --backend=tty" ;;
    *"cat > "*) cat > /dev/null ;;
    *"python3 /tmp/greetd-login-check.py"*) printf '%s\\n' "$*" > "$FAKE_LOG"; echo "$FAKE_LOGIN" ;;
    *renderD*) echo "$FAKE_RENDER" ;;
    *pgrep*) printf '%s' "$FAKE_MISSING" ;;
esac
"""


def run(tmp_path, greetd="yes", login="GREETD_LOGIN_OK", render="yes", missing="", require="0"):
    fake = tmp_path / "sshpass"
    fake.write_text(FAKE_SSHPASS)
    fake.chmod(0o755)
    env = os.environ | {
        "PATH": f"{tmp_path}:{os.environ['PATH']}", "FAKE_LOG": str(tmp_path / "log"),
        "FAKE_GREETD": greetd, "FAKE_LOGIN": login, "FAKE_RENDER": render,
        "FAKE_MISSING": missing, "REQUIRE_SESSION": require, "DISPLAY": "",
        "SESSION_ATTEMPTS": "2", "SESSION_DELAY": "0",
    }
    return subprocess.run([REPO / "scripts/installed-session-qemu.sh", "2222"],
                          env=env, cwd=tmp_path, text=True, capture_output=True)


def test_the_login_starts_the_session_entry_of_the_image(tmp_path):
    result = run(tmp_path, require="1")
    assert result.returncode == 0, result.stderr
    assert "INSTALLED_SESSION_OK" in result.stdout
    assert "greetd-login-check.py tester testpassword xfwl4 --backend=tty" in (tmp_path / "log").read_text()


@pytest.mark.parametrize("require", ["0", "1"])
def test_a_refused_login_fails(tmp_path, require):
    assert run(tmp_path, login="", require=require).returncode != 0


@pytest.mark.parametrize("require", ["0", "1"])
def test_a_session_that_does_not_come_up_fails(tmp_path, require):
    result = run(tmp_path, missing="xfwl4 ", require=require)
    assert result.returncode != 0
    assert "Not running: xfwl4" in result.stderr


@pytest.mark.parametrize("gap", [{"greetd": "no"}, {"render": "no"}])
def test_what_could_not_be_tested_is_a_warning_or_an_error(tmp_path, gap):
    result = run(tmp_path, **gap)
    assert result.returncode == 0 and "::warning::" in result.stdout
    assert "INSTALLED_SESSION_OK" not in result.stdout
    assert run(tmp_path, **gap, require="1").returncode != 0


def test_the_boot_test_requires_the_session_and_the_plain_test_runs_the_check():
    justfile = (REPO / "iso.justfile").read_text()
    body = justfile[justfile.index("\nplain-test-qemu"):justfile.index("\nplain-login-qemu")]
    assert body.index("plain-login-qemu") < body.index("installed-session-qemu.sh")
    workflow = (REPO / ".github/workflows/build-multirunner.yml").read_text()
    job = workflow[workflow.index("\n  boot_test:\n    name:"):workflow.index("\n  secure_boot_sign:\n")]
    assert "REQUIRE_SESSION: '1'" in job
    assert "plain-test-qemu xfce-linux" in job
    assert "virtio-vga-gl" in job
    assert not re.search(r"continue-on-error", job)
