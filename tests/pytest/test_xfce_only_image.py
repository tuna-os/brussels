"""Brussels is an XFCE-only product with no image-owned user account.

The image builds on GNOME OS. Its parent image ships the GNOME session
entries. A plain `rm` in the BuildStream layer leaves the parent's copy (this is
why the GNOME Shell welcome tour came up on an installed system), and an OCI
whiteout in the layer broke `podman pull`. `just export` removes the entries
while it squashes the image. The image also must not ship or autologin a user
(brussels#342): the installer makes the first account.
"""

import json
import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
OCI = REPO / "elements" / "oci" / "xfce-linux.bst"
STACK = REPO / "elements" / "oci" / "layers" / "xfce-linux-stack.bst"
CLUSTER = REPO / "elements" / "xfce-linux" / "xfce-linux-cluster.bst"


def script() -> str:
    data = yaml.safe_load(OCI.read_text())
    return "\n".join(str(c) for c in data["config"]["commands"])


def stack_commands() -> str:
    data = yaml.safe_load(STACK.read_text())
    return "\n".join(str(c) for c in data["public"]["bst"]["integration-commands"])


JUST = REPO / "just" / "buildstream.just"


def export_recipe() -> str:
    text = JUST.read_text()
    return text[text.index("# Squash, inject build-date VERSION_ID") : text.index("podman rmi")]


def test_export_removes_every_gnome_session_entry_while_it_squashes():
    """A layer whiteout broke `podman pull` (run 46247113959); the squash step removes them."""
    text = export_recipe()
    assert "--squash-all" in text
    for path in (
        "/usr/share/wayland-sessions/gnome*.desktop",
        "/usr/share/wayland-sessions/weston*.desktop",
        "/usr/share/xsessions/gnome*.desktop",
        "/usr/share/applications/gnome-initial-setup.desktop",
        "/usr/share/applications/org.gnome.Tour.desktop",
        "/etc/xdg/autostart/gnome-initial-setup*.desktop",
    ):
        assert path in text, f"export does not remove {path}"


def test_export_stops_if_xfwl4_is_missing_or_a_gnome_session_survives():
    text = export_recipe()
    assert "test -f /usr/share/wayland-sessions/xfwl4.desktop" in text
    assert "! ls /usr/share/wayland-sessions/gnome*.desktop" in text
    # One session only: regreet preselects the first one it finds, and that was Weston.
    assert 'test "$(ls /usr/share/wayland-sessions)" = xfwl4.desktop' in text


def test_the_layer_makes_no_whiteouts_and_still_requires_xfwl4():
    text = script()
    assert ".wh." not in text, "an OCI whiteout in the layer breaks podman pull (run 46247113959)"
    assert "test -f /layer/usr/share/wayland-sessions/xfwl4.desktop" in text


def test_the_default_session_is_xfwl4_and_nobody_logs_in_automatically():
    conf = stack_commands()
    greetd = (REPO / "elements" / "xfce-linux" / "greetd.bst").read_text()
    xfce4 = (REPO / "elements" / "xfce-linux" / "xfce4-session.bst").read_text()
    assert "wayland-sessions/xfce-wayland.desktop" in xfce4  # removed: xfwl4 is the only session
    assert "initial_session" not in greetd
    # greetd starts regreet on weston's kiosk shell, and regreet lists
    # /usr/share/wayland-sessions, where the only entry is xfwl4.desktop.
    assert 'command = "env GTK_USE_PORTAL=0 GDK_DEBUG=no-portals dbus-run-session weston --shell=kiosk-shell.so -- /usr/bin/regreet"' in greetd
    assert "/usr/share/wayland-sessions" in greetd
    assert "resources/xfwl4.desktop.in" in (REPO / "elements" / "xfce-linux" / "xfwl4.bst").read_text()
    assert "|| true" not in "\n".join(
        line for line in conf.splitlines() if "greetd" in line or "set-default" in line
    ), "a missing display manager must fail the build"
    assert "AutomaticLogin" not in conf
    assert "AutomaticLogin" not in script()


def test_the_image_creates_no_user_account():
    for path in (REPO / "files").rglob("*.conf"):
        if "sysusers.d" in str(path):
            users = [line for line in path.read_text().splitlines() if re.match(r"\s*u\s", line)]
            assert not users, f"{path.relative_to(REPO)} creates a user: {users}"
    assert not list((REPO / "files").rglob("xfce-home.conf"))
    text = script() + stack_commands()
    assert "sudoers.d/xfce" not in text
    assert "AccountsService/users/xfce" not in text
    assert "xfce::" not in text


def test_the_image_blanks_no_password():
    """An empty password field in /etc/shadow is a login with no password."""
    text = script() + stack_commands()
    assert not re.search(r"^\s*sed\b.*:[^:\s]*::", text, re.M), "a command empties a password field"
    assert not re.search(r"\bpasswd\s+(-d|--delete)\b", text)


def test_the_iso_installer_creates_the_first_account():
    """The image ships no account and root is locked, so an install that
    creates no user has no way to log in (brussels#290)."""
    catalog = json.loads((REPO / "xfce-linux/src/etc/bootc-installer/images.json").read_text())
    for entry in catalog["images"]:
        assert entry.get("needs_user_creation", True) is True, entry["imgref"]


def test_the_groups_the_live_session_names_stay():
    groups = (REPO / "files/etc-config/usr/lib/sysusers.d/xfce-groups.conf").read_text()
    for group in ("wheel", "nopasswdlogin", "video", "render"):
        assert re.search(rf"^g {group}\b", groups, re.M)
    assert "xfce-linux/etc-config.bst" in CLUSTER.read_text()
