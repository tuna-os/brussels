#!/usr/bin/bash
# scripts/installed-session-qemu.sh
# Log in to the installed system in QEMU through greetd, as a person at the
# greeter does, and require the XFCE session (brussels#160).
#
# An image without greetd (the published one, until this composition is
# published) is skipped. Without a render node xfwl4 cannot start (#350), so
# only the login is required there. REQUIRE_SESSION=1 turns both into errors.

set -euo pipefail

SSH_PORT="${1:?usage: installed-session-qemu.sh <ssh_port>}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/lib-install-qemu.sh
source "${SCRIPT_DIR}/lib-install-qemu.sh"

# shellcheck disable=SC2086 # SSH_OPTS is a list of options
guest() { sshpass -p "${INSTALL_PASSWORD}" ssh $SSH_OPTS -p "${SSH_PORT}" "${INSTALL_USER}@127.0.0.1" "$@"; }
guest_sudo() { guest "sudo -k -S -p '' $1" <<<"${INSTALL_PASSWORD}"; }

skip() {
  if [[ "${REQUIRE_SESSION:-0}" == 1 ]]; then
    echo "ERROR: $1" >&2
    exit 1
  fi
  echo "::warning::$1"
  exit 0
}

[[ "$(guest 'test -e /usr/lib/systemd/system/greetd.service && echo yes || echo no')" == yes ]] ||
  skip "the installed image has no greetd: the greeter login was not tested"

SESSION="$(guest "sed -n 's/^Exec=//p' /usr/share/wayland-sessions/xfwl4.desktop | head -n 1")"
[[ -n "${SESSION}" ]] || {
  echo "ERROR: the installed image has no xfwl4 session" >&2
  exit 1
}

guest 'cat > /tmp/greetd-login-check.py' <"${SCRIPT_DIR}/greetd-login-check.py"
RESULT="$(guest_sudo "python3 /tmp/greetd-login-check.py ${INSTALL_USER} ${INSTALL_PASSWORD} ${SESSION}")" || true
if ! grep -qx GREETD_LOGIN_OK <<<"${RESULT}"; then
  echo "ERROR: greetd did not log ${INSTALL_USER} in: ${RESULT:-no output}" >&2
  guest_sudo 'journalctl -b -u greetd --no-pager -n 50' >&2 || true
  exit 1
fi
echo "greetd logged ${INSTALL_USER} in and started: ${SESSION}"

[[ "$(guest 'ls /dev/dri/renderD* >/dev/null 2>&1 && echo yes || echo no')" == yes ]] ||
  skip "the VM has no render node, so xfwl4 cannot start: the session was not tested"

MISSING=unknown
for _ in $(seq 1 "${SESSION_ATTEMPTS:-36}"); do
  # shellcheck disable=SC2016 # expands on the installed system
  MISSING="$(guest 'for p in xfwl4 xfce4-session xfce4-panel xfdesktop; do pgrep -u "$(id -u)" -x "$p" >/dev/null || printf "%s " "$p"; done')" ||
    MISSING="unknown (ssh failed)"
  [[ -z "${MISSING}" ]] && break
  sleep "${SESSION_DELAY:-5}"
done

# With virgl the QEMU monitor has no surface to read, so take the X window.
if [[ -n "${DISPLAY:-}" ]] && command -v import >/dev/null; then
  sleep "${SESSION_DRAW_DELAY:-15}"
  timeout 60 import -silent -window root png:installed-session.png || true
fi

if [[ -n "${MISSING}" ]]; then
  echo "ERROR: the XFCE session did not come up. Not running: ${MISSING}" >&2
  guest_sudo 'journalctl -b --no-pager -n 150' >&2 || true
  exit 1
fi
echo "INSTALLED_SESSION_OK: xfwl4, xfce4-session, xfce4-panel and xfdesktop run as ${INSTALL_USER}"
