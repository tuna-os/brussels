"""An install must end with an account that can log in, and no account with an
empty password (brussels#290). These tests run the scripts with a fake sshpass."""

import json
import os
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
LOCKED = "root:x:0:0::/root:/bin/bash\nroot:!*:20000::::::\n"
EMPTY = "root:x:0:0::/root:/bin/bash\nroot::20000::::::\n"

FAKE_SSHPASS = """#!/usr/bin/bash
printf '%s\\n' "$*" >> "$FAKE_LOG"
case "$*" in
    *"sudo "*) read -r given; [ "$given" = "$FAKE_PASSWORD" ] || exit 1; printf '%s' "$FAKE_ACCOUNTS" ;;
    *) [ "$2" = "$FAKE_PASSWORD" ] || { echo 'Permission denied' >&2; exit 5; } ;;
esac
"""


def check(accounts: str) -> int:
    script = REPO / "scripts/check-empty-passwords.sh"
    return subprocess.run([script], input=accounts, text=True, capture_output=True).returncode


@pytest.mark.parametrize("accounts, ok", [
    (LOCKED, True),
    (EMPTY, False),
    (LOCKED + "guest::20000::::::\n", False),
    ("", False),
])
def test_empty_password_fields_are_found(accounts, ok):
    assert (check(accounts) == 0) is ok


def test_lint_checks_the_exported_image():
    text = (REPO / "Justfile").read_text()
    lint = text[text.index("\nlint:"):].split("# ──")[0]
    assert "check-empty-passwords.sh" in lint


def login(tmp_path, password="testpassword", accounts=LOCKED):
    fake = tmp_path / "sshpass"
    fake.write_text(FAKE_SSHPASS)
    fake.chmod(0o755)
    env = os.environ | {
        "PATH": f"{tmp_path}:{os.environ['PATH']}", "FAKE_LOG": str(tmp_path / "log"),
        "FAKE_PASSWORD": password, "FAKE_ACCOUNTS": accounts,
        "LOGIN_ATTEMPTS": "2", "LOGIN_DELAY": "0",
    }
    return subprocess.run([REPO / "scripts/installed-login-qemu.sh", "2222"],
                          env=env, text=True, capture_output=True)


def test_login_passes_with_the_account_of_the_recipe(tmp_path):
    result = login(tmp_path)
    assert result.returncode == 0, result.stderr
    assert "::warning::" not in result.stdout


def test_login_fails_when_the_account_does_not_work(tmp_path):
    assert login(tmp_path, password="another").returncode != 0


def test_login_warns_about_an_empty_root_password(tmp_path):
    result = login(tmp_path, accounts=EMPTY)
    assert result.returncode == 0, result.stderr
    assert "::warning::" in result.stdout


@pytest.mark.parametrize("flag, has_user", [(True, True), (None, True), (False, False)])
def test_the_test_recipe_follows_the_shipped_account_flag(tmp_path, flag, has_user):
    etc = REPO / "xfce-linux/src/etc/bootc-installer"
    images = json.loads((etc / "images.json").read_text())
    for entry in images["images"]:
        entry.pop("needs_user_creation", None)
        if flag is not None:
            entry["needs_user_creation"] = flag
    (tmp_path / "images.json").write_text(json.dumps(images))
    out = tmp_path / "out.json"
    program = f"""
        SSH_PORT=1; DISK=/dev/vda; MONITOR_LIVE=
        source {REPO}/scripts/lib-install-qemu.sh
        lib_shipped_recipe() {{ SHIPPED_RECIPE=$(cat {etc}/recipe.json); SHIPPED_IMAGES=$(cat {tmp_path}/images.json); }}
        lib_build_recipe {out} host '{{"type":"none"}}' oci:/x
    """
    subprocess.run(["bash", "-c", program], check=True, capture_output=True, text=True)
    recipe = json.loads(out.read_text())
    assert ("user" in recipe) is has_user
    if has_user:
        assert recipe["user"]["username"] and recipe["user"]["password"]


def test_the_plain_test_logs_in():
    text = (REPO / "iso.justfile").read_text()
    body = text[text.index("\nplain-test-qemu"):text.index("\nplain-login-qemu")]
    assert body.index("plain-wait-boot") < body.index("plain-login-qemu")
