"""The installed image must ship no development access defaults (brussels#290).

Two checks, for the same class of defect:

* Source: no element, and no file that an element stages, may write a sudo rule
  with no password, set or blank a password, log a user in automatically, or
  add a member to nopasswdlogin. The live ISO (xfce-linux/src/) needs these and
  is out of scope.
* Image: `just lint` runs scripts/check-*.sh on the exported image, which also
  covers what a junction brings in. test_installed_login.py tests the password
  and sudo scripts; the autologin script is tested here.
"""

import os
import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
CHECK_AUTOLOGIN = REPO / "scripts/check-autologin.sh"

RULES = {
    "sudo with no password": re.compile(r"NOPASSWD|!authenticate"),
    "sets or blanks a password": re.compile(
        r"\bpasswd\s+(?:\S+\s+)*(?:-\w*d\w*|--delete)(?!\S)"
        r"|\bchpasswd\b"
        r"|\b(?:useradd|usermod)\b.*\s(?:-p|--password)\b"
        r"|(?:\bsed\b|\btee\b|>).*etc/shadow\b"
        r"|\bRootPassword="
        r"|\bpasswd\.(?:plaintext|hashed)-password\."
    ),
    "logs a user in automatically": re.compile(r"autologin|AutomaticLogin|TimedLogin|initial_session", re.I),
    "adds a member to nopasswdlogin": re.compile(
        r"^\s*(?:- )?m\s+\S+\s+nopasswdlogin\b"
        r"|\b(?:useradd|usermod|gpasswd|adduser|groupmems)\b.*\bnopasswdlogin\b"
        r"|\bnopasswdlogin:[^:]*:[^:]*:\S"
    ),
}


def violations(text: str) -> list[str]:
    """The rules that the non-comment lines break. A `\\` joins two lines."""
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    lines = re.sub(r"\\\n\s*", " ", code).splitlines()
    return [f"{rule}: {line.strip()}" for line in lines for rule, regex in RULES.items() if regex.search(line)]


def test_no_element_or_staged_file_ships_an_access_default():
    paths = sorted((REPO / "elements").rglob("*.bst"))
    paths += sorted(p for p in (REPO / "files").rglob("*") if p.is_file())
    assert {REPO / "elements/oci/xfce-linux.bst", REPO / "files/etc-config/usr/lib/sysusers.d/xfce-groups.conf"} <= set(paths)
    found = {
        str(path.relative_to(REPO)): bad
        for path in paths
        if (bad := violations(path.read_text(errors="replace")))
    }
    assert not found, f"development access default in the installed image: {found}"


@pytest.mark.parametrize("line", [
    # The lines that shipped, from the issue.
    'sed -i "s|^root:[^:]*:|root::|" /layer/etc/shadow',
    "echo 'xfce ALL=(ALL) NOPASSWD: ALL' > /layer/etc/sudoers.d/xfce",
    "AutomaticLoginEnable=True",
    "AutomaticLogin=xfce",
    "m xfce nopasswdlogin",
    "RootPassword=root",
    # The other forms of the same defaults.
    "Defaults !authenticate",
    "- passwd -d root",
    "passwd --root /layer --delete root",
    "echo root:root | chpasswd",
    "useradd -m -p '' dev",
    "sed -i 's/^root:[^:]*:/root::/' \\\n  /layer/etc/shadow",
    "[initial_session]",
    "ExecStart=-/usr/bin/agetty --autologin root - $TERM",
    "usermod -aG nopasswdlogin xfce",
    "nopasswdlogin:x:970:xfce",
])
def test_the_source_rules_find_each_default(line):
    assert violations(line)


@pytest.mark.parametrize("line", [
    "# m xfce nopasswdlogin",
    "    # no NOPASSWD rule here",
    "g nopasswdlogin - -",
    "nopasswdlogin:x:970:",
    "%wheel ALL=(ALL) ALL",
    "password include system-auth",
    "passwd -l root",
    "sed -i '/box-shadow/d' gtk.css",
    "[default_session]",
])
def test_the_source_rules_accept_ordinary_lines(line):
    assert not violations(line)


GREETD = """[terminal]
vt = 1

[default_session]
command = "weston --shell=kiosk-shell.so -- /usr/bin/regreet"
user = "greeter"
"""
GETTY = "[Service]\nExecStart=-/usr/bin/agetty -o '-- \\\\u' --noreset --noclear - ${TERM}\n"
IMAGE = {
    "etc/greetd/config.toml": GREETD,
    "etc/group": "wheel:x:10:\nnopasswdlogin:x:970:\n",
    "usr/lib/systemd/system/getty@.service": GETTY,
}


def check_image(root: Path, files: dict[str, str]) -> subprocess.CompletedProcess:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return subprocess.run([CHECK_AUTOLOGIN, root], text=True, capture_output=True)


@pytest.mark.parametrize("extra", [
    {},
    {"etc/greetd/config.toml": GREETD + "# [initial_session]\n"},
    {"etc/greetd/config.toml": GREETD.replace('user = "greeter"\n', "")},
    {"etc/greetd/config.toml": GREETD + '\n[other]\nuser = "nobody"\n'},
    {"etc/gdm/custom.conf": "[daemon]\n#AutomaticLoginEnable=True\nAutomaticLoginEnable=False\n"},
])
def test_an_image_that_asks_for_a_login_passes(tmp_path, extra):
    result = check_image(tmp_path, IMAGE | extra)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("extra", [
    {"etc/greetd/config.toml": GREETD + '\n[initial_session]\ncommand = "xfwl4"\nuser = "xfce"\n'},
    {"etc/greetd/config.toml": GREETD + 'initial_session = { command = "xfwl4", user = "xfce" }\n'},
    {"etc/greetd/config.toml": GREETD.replace("greeter", "xfce")},
    {"etc/greetd/config.toml": GREETD.replace('"greeter"', "'root'  # dev")},
    {"etc/gdm/custom.conf": "[daemon]\nAutomaticLoginEnable = true\nAutomaticLogin=xfce\n"},
    {"etc/gdm/custom.conf": "[daemon]\nTimedLoginEnable=True\n"},
    {"etc/group": "nopasswdlogin:x:970:xfce\n"},
    {"etc/systemd/system/getty@tty1.service.d/dev.conf": "[Service]\nExecStart=-/sbin/agetty --autologin root - $TERM\n"},
    {"usr/lib/systemd/system/serial-getty@.service": "[Service]\nExecStart=-/sbin/agetty -a root - $TERM\n"},
])
def test_an_image_that_logs_a_user_in_fails(tmp_path, extra):
    result = check_image(tmp_path, IMAGE | extra)
    assert result.returncode == 1
    assert "login without a password" in result.stderr


@pytest.mark.parametrize("missing", ["etc/greetd/config.toml", "etc/group", "usr/lib/systemd/system/getty@.service"])
def test_a_tree_that_is_not_the_image_fails(tmp_path, missing):
    """A check that reads nothing must not pass."""
    result = check_image(tmp_path, {k: v for k, v in IMAGE.items() if k != missing})
    assert result.returncode == 2


FAKE_PODMAN = """#!/usr/bin/bash
echo "$*" >> "$FAKE_LOG"
case "$*" in
    "image mount "*) echo "$FAKE_ROOT" ;;
    *"cat /etc/passwd /etc/shadow") printf 'root:x:0:0::/root:/bin/bash\\nroot:!*:20000::::::\\n' ;;
    *sudoers*) echo '%wheel ALL=(ALL) ALL' ;;
esac
"""


@pytest.mark.parametrize("group, ok", [("nopasswdlogin:x:970:\n", True), ("nopasswdlogin:x:970:xfce\n", False)])
def test_just_lint_stops_on_an_autologin(tmp_path, group, ok):
    """Run the commands of the lint recipe with a fake podman."""
    text = (REPO / "Justfile").read_text()
    body = text[text.index("\nlint:\n") + len("\nlint:\n"):].split("\n# ──")[0]
    body = re.sub(r"^    ", "", body, flags=re.M)
    body = body.replace("{{image_name}}", "brussels").replace("{{image_tag}}", "latest")
    assert "{{" not in body
    fakes = tmp_path / "bin"
    fakes.mkdir()
    for name, script in {"podman": FAKE_PODMAN, "sudo": '#!/usr/bin/bash\nexec "$@"\n'}.items():
        (fakes / name).write_text(script)
        (fakes / name).chmod(0o755)
    root = tmp_path / "root"
    check_image(root, IMAGE | {"etc/group": group})
    log = tmp_path / "log"
    env = os.environ | {"PATH": f"{fakes}:{os.environ['PATH']}", "FAKE_ROOT": str(root), "FAKE_LOG": str(log)}
    result = subprocess.run(["bash", "-c", body], cwd=REPO, env=env, text=True, capture_output=True)
    assert (result.returncode == 0) is ok, result.stderr
    calls = log.read_text()
    assert "image mount brussels:latest" in calls
    assert "image umount brussels:latest" in calls, "the image stays mounted"
