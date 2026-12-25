#!/usr/bin/bash
# Live-environment setup for the xfce-linux ISO installer image.
#
# Runs inside the final xfce-linux container stage with:
#   --cap-add sys_admin --security-opt label=disable
#
# This script handles: live user, greetd autologin into XFCE Wayland session,
# tuna-installer autostart, and live-environment hardening.

set -exo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# ── Branding ──────────────────────────────────────────────────────────────────
# Names, the live hostname and the installer strings below come from
# tunaos.toml, as this commit renders it (files/branding/generated/branding.env,
# which the Containerfile copies here). The image carries the same file
# (xfce-linux/branding.bst), but a pull request builds its ISO from an image published earlier.
# shellcheck source=/dev/null
. "$SCRIPT_DIR/sibling-branding.env"

# Fill the @SIBLING_*@ and @TUNAOS_PROJECT_NAME@ tokens of an installer file.
render_branding() {
    sed -e "s|@SIBLING_NAME@|${SIBLING_NAME}|g" \
        -e "s|@SIBLING_DESCRIPTION@|${SIBLING_DESCRIPTION}|g" \
        -e "s|@TUNAOS_PROJECT_NAME@|${TUNAOS_PROJECT_NAME}|g" "$1" > "$2"
    if grep -q '@[A-Z_]*@' "$2"; then
        echo "ERROR: unrendered branding token in $2" >&2
        exit 1
    fi
}

# ── VERSION_ID ────────────────────────────────────────────────────────────────
if grep -q '^VERSION_ID=' /usr/lib/os-release 2>/dev/null; then
    sed -i 's/^VERSION_ID=.*/VERSION_ID=latest/' /usr/lib/os-release
else
    echo 'VERSION_ID=latest' >> /usr/lib/os-release
fi

# ── Live user ─────────────────────────────────────────────────────────────────
# Create or ensure liveuser exists with no password
if ! getent passwd liveuser >/dev/null 2>&1; then
    # Try to create with UID 1000, but fall back to auto-assign if taken
    useradd --create-home --uid 1000 --user-group \
        --comment "Live User" liveuser 2>/dev/null || \
    useradd --create-home --user-group \
        --comment "Live User" liveuser
fi
# Remove password for passwordless login
passwd --delete liveuser 2>/dev/null || true

# Debug builds: enable SSH and root access for testing.
if [[ "${DEBUG:-0}" == "1" ]]; then
    echo "liveuser:live" | chpasswd
    passwd --unlock root
    echo "root:root" | chpasswd

    mkdir -p /etc/systemd/system-preset
    echo "enable sshd.service" > /etc/systemd/system-preset/90-live-debug.preset
    mkdir -p /etc/systemd/system/multi-user.target.wants
    ln -sf /usr/lib/systemd/system/sshd.service \
        /etc/systemd/system/multi-user.target.wants/sshd.service

    cat >> /etc/ssh/sshd_config << 'SSHEOF'
PermitEmptyPasswords no
PasswordAuthentication yes
PermitRootLogin yes
SSHEOF

    mkdir -p /etc/firewalld/zones
    cat > /etc/firewalld/zones/public.xml << 'FWEOF'
<?xml version="1.0" encoding="utf-8"?>
<zone>
  <short>Public</short>
  <service name="ssh"/>
  <service name="mdns"/>
  <service name="dhcpv6-client"/>
</zone>
FWEOF

    cat > /usr/lib/systemd/system/debug-ssh-banner.service << 'BANNEREOF'
[Unit]
Description=Print SSH connection info to serial console
After=sshd.service network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/bin/bash -c '\
  IP=$(hostname -I | awk "{print \$1}"); \
  echo ""; \
  echo "========================================"; \
  echo " DEBUG SSH READY"; \
  echo " ssh liveuser@${IP:-<no-ip>}  (password: live)"; \
  echo " ssh root@${IP:-<no-ip>}      (password: root)"; \
  echo "========================================"; \
  echo ""'
StandardOutput=journal+console

[Install]
WantedBy=multi-user.target
BANNEREOF
    systemctl enable debug-ssh-banner.service
fi

# Passwordless sudo for liveuser
echo 'liveuser ALL=(ALL) NOPASSWD: ALL' > /etc/sudoers.d/liveuser
chmod 0440 /etc/sudoers.d/liveuser

# ── GNOME initial-setup skip ──────────────────────────────────────────────────
mkdir -p /home/liveuser/.config
touch /home/liveuser/.config/gnome-initial-setup-done
chown -R liveuser:liveuser /home/liveuser/.config

# ── Autologin into the XFCE Wayland session ──────────────────────────────────
# xfce-linux ships the xfwl4 session (wayland-sessions/xfwl4.desktop).
# The ISO is built from the last PUBLISHED image, which is either GDM-based
# (older) or greetd-based (composed image). The display manager is chosen by
# what the payload contains: greetd's initial_session, or GDM's AutomaticLogin
# (with FallbackSession set, since GDM reads that key rather than
# DefaultSession for a user with no saved session).
#
# The session name must exist in the payload image. The image called it
# xfce-wayland before the source build (#300) and xfwl4 after it, and the ISO
# is built from the last PUBLISHED image, which can be older than this
# script. With a name that the display manager does not find, GDM logs the live user into
# the GNOME session that gnome-build-meta also ships, with no error: the ISO
# then boots to GNOME Shell (#315). So take the name from the image, and
# stop the build when the image has no XFCE Wayland session at all.
LIVE_SESSION=""
for candidate in xfwl4 xfce-wayland; do
    if [ -f "/usr/share/wayland-sessions/${candidate}.desktop" ]; then
        LIVE_SESSION="${candidate}"
        break
    fi
done
if [ -z "${LIVE_SESSION}" ]; then
    echo "ERROR: the payload image has no XFCE Wayland session (xfwl4.desktop or xfce-wayland.desktop)" >&2
    exit 1
fi
echo "Live session: ${LIVE_SESSION}"
LIVE_EXEC="$(sed -n 's/^Exec=//p' "/usr/share/wayland-sessions/${LIVE_SESSION}.desktop" | head -n1)"
test -n "${LIVE_EXEC}"
# Desktop-entry field codes (%u, %f ...) are not valid in a greetd command,
# and the value is embedded in a TOML string.
LIVE_EXEC="$(printf '%s' "${LIVE_EXEC}" | sed 's/ *%[a-zA-Z%]//g')"
case "${LIVE_EXEC}" in
    *[\"\\]*) echo "ERROR: unsupported characters in Exec= of ${LIVE_SESSION}.desktop" >&2; exit 1 ;;
esac
if [ -f /usr/lib/systemd/system/greetd.service ]; then
    DISPLAY_MANAGER=greetd
    mkdir -p /etc/greetd
    cat > /etc/greetd/config.toml << GREETDEOF
[terminal]
vt = 1

[default_session]
command = "env GTK_USE_PORTAL=0 GDK_DEBUG=no-portals dbus-run-session weston --shell=kiosk-shell.so -- /usr/bin/regreet"
user = "greeter"

[initial_session]
command = "${LIVE_EXEC}"
user = "liveuser"
GREETDEOF
else
    DISPLAY_MANAGER=gdm
    mkdir -p /etc/gdm
    cat > /etc/gdm/custom.conf << GDMEOF
[daemon]
AutomaticLoginEnable=True
AutomaticLogin=liveuser
FallbackSession=${LIVE_SESSION}
DefaultSession=${LIVE_SESSION}
WaylandEnable=True
GDMEOF
fi
echo "Display manager configured: ${DISPLAY_MANAGER}"

# Tell AccountsService that liveuser should use the xfwl4 session
# (the GDM path needs it). Without this, GDM may fall back to whatever session was last used globally.
mkdir -p /var/lib/AccountsService/users
cat > /var/lib/AccountsService/users/liveuser << ACEOF
[User]
Session=${LIVE_SESSION}
XSession=${LIVE_SESSION}
SystemAccount=false
ACEOF

# ── Mask sleep/suspend ────────────────────────────────────────────────────────
systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target

# ── /var/tmp tmpfs ────────────────────────────────────────────────────────────
cat > /usr/lib/systemd/system/var-tmp.mount << 'UNITEOF'
[Unit]
Description=Large tmpfs for /var/tmp in the live environment

[Mount]
What=tmpfs
Where=/var/tmp
Type=tmpfs
Options=size=8G,nr_inodes=1m

[Install]
WantedBy=local-fs.target
UNITEOF
systemctl enable var-tmp.mount

# ── Live-ready marker service ─────────────────────────────────────────────────
# CI boot verification greps for XFCE_LINUX_LIVE_READY in the serial log.
cat > /usr/lib/systemd/system/live-ready.service << 'LREOF'
[Unit]
Description=Live environment ready marker
After=display-manager.service
Requires=display-manager.service

[Service]
Type=oneshot
ExecStart=/bin/echo XFCE_LINUX_LIVE_READY
StandardOutput=journal+console
StandardError=journal+console

[Install]
WantedBy=multi-user.target
LREOF
systemctl enable live-ready.service

# ── Session smoke marker ──────────────────────────────────────────────────────
# live-ready only proves that the display manager (greetd or GDM, whichever
# the payload ships) started. This unit waits for the autologin
# session to come up (xfwl4, xfce4-session, xfce4-panel, xfdesktop running
# as liveuser) and writes XFCE_LINUX_SESSION_READY to the serial console, or
# XFCE_LINUX_SESSION_FAILED with the process list after 4 minutes.
# scripts/live-boot-check.sh (build-iso.yml) gates on the token.
#
# Both markers go through journald. A unit that opens /dev/ttyS0 itself loses it
# when serial-getty@ttyS0 starts and hangs up the line, and its report is gone.
cat > /usr/libexec/xfce-linux-session-check << 'SCEOF'
#!/bin/sh
for _ in $(seq 1 48); do
  missing=""
  for p in xfwl4 xfce4-session xfce4-panel xfdesktop; do
    pgrep -u liveuser -x "$p" >/dev/null || missing="$missing $p"
  done
  if [ -z "$missing" ]; then
    echo XFCE_LINUX_SESSION_READY
    exit 0
  fi
  sleep 5
done
echo "XFCE_LINUX_SESSION_FAILED missing:$missing"
ps -u liveuser -o pid=,comm= || true
exit 1
SCEOF
chmod 0755 /usr/libexec/xfce-linux-session-check
cat > /usr/lib/systemd/system/session-ready.service << 'SREOF'
[Unit]
Description=Live XFCE session smoke marker
After=live-ready.service

[Service]
Type=oneshot
ExecStart=/usr/libexec/xfce-linux-session-check
StandardOutput=journal+console
StandardError=journal+console

[Install]
WantedBy=multi-user.target
SREOF
systemctl enable session-ready.service

# fisherman scratch space
mkdir -p /var/fisherman-tmp

# ── Installer configuration ───────────────────────────────────────────────────
mkdir -p /etc/bootc-installer
render_branding "$SCRIPT_DIR/etc/bootc-installer/images.json" /etc/bootc-installer/images.json
render_branding "$SCRIPT_DIR/etc/bootc-installer/recipe.json" /etc/bootc-installer/recipe.json
touch /etc/bootc-installer/live-iso-mode

# tuna-installer frontends read /etc/tuna-installer/ (INSTALLER-FRONTENDS.md).
# The install payload is the OCI layout that iso.justfile binds in
# /etc/bootc-installer/media-input.json, not a containers-storage store.
mkdir -p /etc/tuna-installer
render_branding "$SCRIPT_DIR/etc/bootc-installer/images.json" /etc/tuna-installer/images.json

# ── Installer autostart (XFCE variant) ────────────────────────────────────────
# org.tunaos.InstallerXfce is built into the ISO from its digest-pinned OCI
# bundle by install-flatpaks.sh; it reads /etc/tuna-installer/ config (INSTALLER-FRONTENDS.md).
INSTALLER_APP_ID="org.tunaos.InstallerXfce"

mkdir -p /etc/xdg/autostart
cat > /etc/xdg/autostart/tuna-installer.desktop << DTEOF
[Desktop Entry]
Name=${SIBLING_INSTALLER_NAME}
Exec=flatpak run ${INSTALLER_APP_ID}
Icon=system-software-install
Terminal=false
Type=Application
NotShowIn=KDE;
DTEOF

mkdir -p /usr/share/applications
cat > /usr/share/applications/xfce-linux-installer.desktop << DTEOF
[Desktop Entry]
Name=${SIBLING_INSTALLER_NAME}
Comment=${SIBLING_INSTALL_TITLE} to your computer
Exec=flatpak run ${INSTALLER_APP_ID}
Icon=system-software-install
Type=Application
Categories=System;
NoDisplay=false
DTEOF

# ── Polkit for live installer ─────────────────────────────────────────────────
# Frontends escalate via `flatpak-spawn --host pkexec /usr/local/bin/fisherman`;
# expose the flatpak-bundled binary there.
FISHERMAN_BIN=$(find /var/lib/flatpak/app/${INSTALLER_APP_ID} -path '*/files/bin/fisherman' -type f 2>/dev/null | head -1)
if [ -n "$FISHERMAN_BIN" ]; then
    mkdir -p /usr/local/bin
    ln -sf "${FISHERMAN_BIN}" /usr/local/bin/fisherman
else
    echo "WARNING: fisherman not found inside ${INSTALLER_APP_ID}" >&2
fi

mkdir -p /usr/share/polkit-1/actions
cat > /usr/share/polkit-1/actions/org.tunaos.Installer.policy << 'POLICYEOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE policyconfig PUBLIC
  "-//freedesktop//DTD PolicyKit Policy Configuration 1.0//EN"
  "http://www.freedesktop.org/standards/PolicyKit/1/policyconfig.dtd">
<policyconfig>
  <action id="org.tunaos.Installer.install">
    <description>Install an operating system to disk</description>
    <message>Authentication is required to install an operating system</message>
    <icon_name>drive-harddisk</icon_name>
    <defaults>
      <allow_any>no</allow_any>
      <allow_inactive>no</allow_inactive>
      <allow_active>yes</allow_active>
    </defaults>
    <annotate key="org.freedesktop.policykit.exec.path">/usr/local/bin/fisherman</annotate>
    <annotate key="org.freedesktop.policykit.exec.allow_gui">true</annotate>
  </action>
</policyconfig>
POLICYEOF

mkdir -p /etc/polkit-1/rules.d
cat > /etc/polkit-1/rules.d/99-live-installer.rules << 'EOF'
polkit.addRule(function(action, subject) {
    if ((action.id === "org.freedesktop.policykit.exec" ||
         action.id === "org.tunaos.Installer.install") &&
            subject.user === "liveuser" && subject.local) {
        return polkit.Result.YES;
    }
});
EOF

# ── VFS containers-storage ────────────────────────────────────────────────────
cat > /etc/containers/storage.conf << 'STOREOF'
[storage]
driver = "vfs"
runroot = "/run/containers/storage"
graphroot = "/var/lib/containers/storage"
STOREOF

# ── /etc/hostname ─────────────────────────────────────────────────────────────
mkdir -p /usr/lib/tmpfiles.d
echo "f /etc/hostname 0644 - - - ${SIBLING_LIVE_HOSTNAME}" > /usr/lib/tmpfiles.d/live-hostname.conf
